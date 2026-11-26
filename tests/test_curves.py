from datetime import date

import numpy as np
import pandas as pd
import pytest

from pce68.data.curves import clearing_price, load, parse_curves, prepare, prepare_days, prices

TZ = "Europe/Madrid"

# Steps repeated in every period: (kind, MW, €/MWh, offered/matched, bid type).
# Supply covers the 2000 MW demand at a price of 50; the complex bid at 90 (80 MW offered, 50 matched) is
# only needed if demand is added. The simple "C" rows duplicate offered rows and must not count; the "C" row
# of the complex bid is kept (column matched).
ROWS = [
    ("V", 100.0, 10.0, "O", "S"),
    ("V", 1991.1, 50.0, "O", "S"),
    ("V", 80.0, 90.0, "O", "C02"),
    ("V", 50.0, 90.0, "C", "C02"),
    ("C", 2000.0, 4000.0, "O", "S"),
    ("V", 100.0, 10.0, "C", "S"),
    ("C", 2000.0, 4000.0, "C", "S"),
    ("V", 9.0, 0.0, "C", "Imp FR"),
]


def num(x: float, decimals: int) -> str:
    """1991.1 -> '1.991,1', as in OMIE's files."""
    s = f"{x:,.{decimals}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def hq_label(k: int) -> str:
    """Period k (from 1) -> 'HxQy', as in OMIE's quarter-hour files."""
    return f"H{(k - 1) // 4 + 1}Q{(k - 1) % 4 + 1}"


def curva_pbc(day: date, n: int, rows=ROWS, label=str) -> str:
    header = (
        f"OMIE - Mercado de electricidad;Fecha Emisi\xf3n :14/05/2025 - 13:30;;{day:%d/%m/%Y};"
        "Mercado diario;;;;\n\n"
        "Periodo;Fecha;Pais;Unidad;Tipo Oferta;Potencia Compra/Venta;Precio Compra/Venta;"
        "Ofertada (O)/Casada (C);Tipolog\xeda de Oferta;\n"
    )
    lines = [
        f"{label(k)};{day:%d/%m/%Y};MI;;{kind};{num(mw, 1)};{num(price, 2)};{oc};{bid_type};"
        for k in range(1, n + 1)
        for kind, mw, price, oc, bid_type in rows
    ]
    return header + "\n".join(lines) + "\n"


# ── Reading


@pytest.mark.parametrize(
    ("day", "n", "resolution"),
    [
        (date(2025, 5, 15), 24, 60),
        (date(2025, 3, 30), 23, 60),  # switch to summer time
        (date(2025, 10, 26), 25, 60),  # switch to winter time
        (date(2025, 10, 15), 96, 15),  # quarter-hour day-ahead market
        (date(2025, 10, 26), 100, 15),
    ],
)
def test_parse_curves_covers_the_local_day(day, n, resolution):
    c = parse_curves(curva_pbc(day, n))
    ts = c["timestamp_utc"].drop_duplicates().reset_index(drop=True)
    assert len(ts) == n and (c["resolution_min"] == resolution).all()
    assert ts.iloc[0] == pd.Timestamp(day).tz_localize(TZ)
    assert (ts.dt.tz_convert(TZ).dt.date == day).all()
    assert ts.diff().dropna().eq(pd.Timedelta(minutes=resolution)).all()


@pytest.mark.parametrize(
    ("day", "n"),
    [(date(2026, 9, 13), 96), (date(2026, 3, 29), 92), (date(2026, 10, 25), 100)],
)
def test_parse_curves_quarter_hour_hq_labels(day, n):
    c = parse_curves(curva_pbc(day, n, label=hq_label))
    ts = c["timestamp_utc"].drop_duplicates().reset_index(drop=True)
    assert len(ts) == n and (c["resolution_min"] == 15).all()
    assert ts.iloc[0] == pd.Timestamp(day).tz_localize(TZ)
    assert ts.iloc[6] == ts.iloc[0] + pd.Timedelta(minutes=90)  # H2Q3 = period 7
    assert ts.diff().dropna().eq(pd.Timedelta(minutes=15)).all()


def test_parse_curves_rejects_unknown_labels():
    with pytest.raises(ValueError):
        parse_curves(curva_pbc(date(2026, 9, 13), 96, label=lambda k: f"H{k}X"))


def test_parse_curves_content():
    c = parse_curves(curva_pbc(date(2025, 5, 15), 24))
    first = c[c["timestamp_utc"] == c["timestamp_utc"].min()]
    supply = first[first["side"] == "supply"].set_index(["price", "bid_type", "matched"])["mw"]
    # the thousands dot and the decimal comma are read correctly; matched simple rows are not added twice
    assert supply[(50.0, "S", False)] == pytest.approx(1991.1)
    assert supply[(10.0, "S", False)] == pytest.approx(100.0)
    assert (10.0, "S", True) not in supply.index
    assert supply[(90.0, "C02", False)] == pytest.approx(80.0)  # offered complex bid
    assert supply[(90.0, "C02", True)] == pytest.approx(50.0)  # and its matched part
    assert supply[(0.0, "Imp FR", True)] == pytest.approx(9.0)  # the matched flow is kept
    demand = first[first["side"] == "demand"]
    assert demand["mw"].tolist() == [2000.0] and demand["price"].tolist() == [4000.0]


def test_parse_curves_uses_es_when_markets_split_and_mi_otherwise():
    # period 2 with market splitting: the ES curve (supply at 5) and the PT one (supply at 70), no MI
    text = curva_pbc(date(2025, 5, 15), 24)
    es = "2;15/05/2025;ES;;V;3.000,0;5,00;O;S;\n2;15/05/2025;ES;;C;1.000,0;4.000,00;O;S;"
    pt = "2;15/05/2025;PT;;V;3.000,0;70,00;O;S;\n2;15/05/2025;PT;;C;1.000,0;4.000,00;O;S;"
    lines = [ln for ln in text.splitlines() if not ln.startswith("2;")] + [es, pt]
    c = parse_curves("\n".join(lines) + "\n")
    p = prices(c)["price_eur_mwh"].tolist()
    assert p[1] == 5.0  # the ES curve; adding ES and PT would give another price
    assert p[0] == p[2] == 50.0  # the rest, MI


def test_parse_curves_rejects_periods_that_do_not_fit():
    with pytest.raises(ValueError):
        parse_curves(curva_pbc(date(2025, 5, 15), 20))


def test_load_joins_and_filters_days(tmp_path):
    for d in (date(2025, 5, 15), date(2025, 5, 16)):
        parse_curves(curva_pbc(d, 24)).to_parquet(tmp_path / f"curves_{d:%Y%m%d}.parquet", index=False)
    assert load(tmp_path)["timestamp_utc"].nunique() == 48
    assert load(tmp_path, [date(2025, 5, 16)])["timestamp_utc"].nunique() == 24
    with pytest.raises(FileNotFoundError):
        load(tmp_path, [date(2020, 1, 1)])


# ── Crossing of the curves


def test_clearing_with_inelastic_demand():
    assert clearing_price([10, 50], [100, 100], [1000], [150]) == 50


def test_clearing_on_a_partly_matched_demand_step():
    # 60 MW pay 100 and 60 MW pay 30; 100 MW are offered at 10 and 100 MW at 50: 100 MW clear at 30
    assert clearing_price([10, 50], [100, 100], [100, 30], [60, 60]) == 30


def test_clearing_on_a_partly_matched_supply_step():
    assert clearing_price([10, 50], [100, 100], [60, 20], [130, 100]) == 50


def test_clearing_when_supply_falls_short_demand_sets_the_price():
    assert clearing_price([10], [100], [1000], [150]) == 1000
    assert clearing_price([10], [100], [1e6], [150]) == 4000  # bounded to the maximum price


# ── Prices with a day's curve


def test_base_prices_and_battery_effect():
    c = parse_curves(curva_pbc(date(2025, 5, 15), 24))
    ts = c["timestamp_utc"].drop_duplicates()
    assert prices(c)["price_eur_mwh"].eq(50.0).all()

    # supply up to 50: 9 + 100 + 1991.1 = 2100.1 MW; the complex bid at 90 adds 50 (matched) or 80 (offered)
    charge = pd.Series(120.0, index=ts)  # 2120 MW of demand: the matched part of the complex bid is enough
    assert prices(c, charge)["price_eur_mwh"].eq(90.0).all()
    assert prices(c, charge, complex_bids="excluded")["price_eur_mwh"].eq(4000.0).all()  # supply falls short
    charge = pd.Series(160.0, index=ts)  # 2160 MW: the offered volume is needed, not just the matched one
    assert prices(c, charge)["price_eur_mwh"].eq(4000.0).all()
    assert prices(c, charge, complex_bids="offered")["price_eur_mwh"].eq(90.0).all()
    with pytest.raises(ValueError):
        prices(c, complex_bids=True)

    discharge = pd.Series(-1950.0, index=ts)  # extra supply: moves the crossing down
    assert prices(c, discharge)["price_eur_mwh"].eq(10.0).all()


def test_prepared_curves_partial_recompute_and_by_days(tmp_path):
    days = [date(2026, 9, 13), date(2026, 9, 14)]
    for d in days:
        parse_curves(curva_pbc(d, 96, label=hq_label)).to_parquet(
            tmp_path / f"curves_{d:%Y%m%d}.parquet", index=False)
    prep = prepare_days(tmp_path, days)
    assert len(prep.periods) == 192
    joined = prepare(load(tmp_path, days))
    np.testing.assert_array_equal(prep.prices(), joined.prices())
    delta = np.zeros(192)
    delta[[5, 100]] = [120.0, -1950.0]
    p = prep.prices()
    p[[5, 100]] = prep.prices(delta, [5, 100])  # only the periods that change
    np.testing.assert_array_equal(p, prep.prices(delta))
    assert p[5] == 90.0 and p[100] == 10.0
    with pytest.raises(FileNotFoundError):
        prepare_days(tmp_path, [date(2020, 1, 1)])


def test_prices_only_change_in_periods_with_delta():
    c = parse_curves(curva_pbc(date(2025, 5, 15), 24))
    ts = c["timestamp_utc"].drop_duplicates()
    r = prices(c, pd.Series({ts.iloc[3]: 120.0}))
    assert r["price_eur_mwh"].tolist() == [50.0] * 3 + [90.0] + [50.0] * 20
    assert np.all(r["timestamp_utc"].to_numpy() == ts.to_numpy())


# ── Old files (up to March 2025): header "Hora", no bid type

# 800 MW at 20 €/MWh offered and not matched (a rejected complex bid): with every offered volume the
# crossing would fall to 20; the matched price is 50 (200 of the 300 MW offered at 50).
OLD_ROWS = [
    ("V", 1000.0, 10.0, "O"), ("V", 800.0, 20.0, "O"), ("V", 300.0, 50.0, "O"), ("V", 400.0, 80.0, "O"),
    ("V", 1000.0, 10.0, "C"), ("V", 200.0, 50.0, "C"),
    ("C", 1200.0, 100.0, "O"), ("C", 1200.0, 100.0, "C"),
]


def old_curva_pbc(day: date, n: int) -> str:
    header = (
        f"OMIE - Mercado de electricidad;Fecha Emisi\xf3n :15/03/2025 - 13:00;;{day:%d/%m/%Y};"
        "Mercado diario;;;;\n\n"
        "Hora;Fecha;Pais;Unidad;Tipo Oferta;Energ\xeda Compra/Venta;Precio Compra/Venta;"
        "Ofertada (O)/Casada (C);\n"
    )
    lines = [f"{k};{day:%d/%m/%Y};MI;;{kind};{num(mw, 1)};{num(price, 2)};{oc};"
             for k in range(1, n + 1) for kind, mw, price, oc in OLD_ROWS]
    return header + "\n".join(lines) + "\n"


def test_old_format_ignores_unmatched_bids_below_the_price():
    c = parse_curves(old_curva_pbc(date(2025, 3, 16), 24))
    assert len(c["timestamp_utc"].unique()) == 24
    assert (c["bid_type"] == "").all()
    for mode in ("matched", "offered", "excluded"):
        assert np.allclose(prices(c, complex_bids=mode)["price_eur_mwh"], 50.0)
    ts = c["timestamp_utc"].drop_duplicates()
    # +100 MW of demand: 100 MW at 50 are left; +300 MW: the supply at 80 is needed
    assert np.allclose(prices(c, pd.Series(100.0, index=ts))["price_eur_mwh"], 50.0)
    assert np.allclose(prices(c, pd.Series(300.0, index=ts))["price_eur_mwh"], 80.0)
    # 300 MW discharged: the supply at 10 covers 1300 >= 1200
    assert np.allclose(prices(c, pd.Series(-300.0, index=ts))["price_eur_mwh"], 10.0)
