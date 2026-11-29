import numpy as np
import pandas as pd

from pce68.model.forecast import (
    FILE_COLUMNS,
    REAL_VARIABLES,
    coverage,
    read_forecast,
    to_hours,
    to_quarter_hours,
)


def forecast_file(tmp_path, n=6, start="2027-03-28 00:00"):
    """Synthetic Excel with the March clock change (on 28/03/2027 at 02:00 it jumps to 03:00)."""
    jump = pd.Timestamp("2027-03-28 02:00")
    hours = [h for h in pd.date_range(start, periods=n + 1, freq="h") if h != jump][:n]
    df = pd.DataFrame({c: np.ones(n) for c in FILE_COLUMNS})
    df["FechaLocal"] = hours
    df["PRECIO_ES"] = np.arange(n) * 10.0
    df["DEMANDA_ES"], df["IMPORT_ES"] = -30000.0, 2000.0
    df["EXPORT_ES"] = pd.Series([-3000.0] * n, dtype=object)
    df.loc[1, "EXPORT_ES"] = "-4011,2vsc"
    path = tmp_path / "f.xlsx"
    df.to_excel(path, index=False)
    return path


def test_read_repairs_the_text_and_warns(tmp_path):
    df, warnings = read_forecast(forecast_file(tmp_path))
    assert df.loc[1, "EXPORT_ES"] == -4011.2 and df["EXPORT_ES"].dtype.kind == "f"
    assert len(warnings) == 1 and "EXPORT_ES" in warnings[0]


def test_to_quarter_hours_signs_hours_and_clock_change(tmp_path):
    df, _ = read_forecast(forecast_file(tmp_path))
    q = to_quarter_hours(df, gas=40.0, co2=75.0, pumped_consumption=-300.0)
    assert len(q) == 4 * len(df) and q["timestamp_utc"].is_monotonic_increasing
    assert q["timestamp_utc"].is_unique
    assert (q["demand"] == 30000.0).all()                               # sign changed
    assert q.loc[0, "net_imports"] == 2000.0 - 3000.0                   # balance = IMPORT + EXPORT (negative)
    assert (q["gas_mibgas_es"] == 40.0).all() and (q["pumped_consumption"] == -300.0).all()
    # the quarter-hour after 01:00 local (00:00 UTC) is 03:00 local: 2 local hours = 1 UTC hour
    step = q["timestamp_utc"].diff().dropna()
    assert step.max() == pd.Timedelta(minutes=15)                       # continuous UTC, no gaps
    mean = to_hours(q.assign(x=q["p_engie"]), ["x"])
    assert len(mean) == len(df) and np.allclose(mean["x"], df["PRECIO_ES"])


def test_coverage_counts_hours_out_of_range():
    ts = pd.date_range("2027-01-01", periods=4, freq="h", tz="UTC")
    ref = pd.DataFrame({c: [0.0, 10.0] for c in REAL_VARIABLES})
    fc = pd.DataFrame({c: [5.0, 5.0, 5.0, 5.0] for c in REAL_VARIABLES}).assign(timestamp_utc=ts)
    fc.loc[0, "solar_pv"] = 99.0
    t = coverage(fc, ref)
    assert t.loc[2027, "solar_pv"] == 25.0 and t.loc[2027, "all_in_range_pct"] == 75.0
    fc.loc[1, "combined_cycle"] = 99.0  # out of range only on combined cycles
    t = coverage(fc, ref)
    assert t.loc[2027, "all_in_range_pct"] == 50.0 and t.loc[2027, "all_in_range_excl_ccgt_pct"] == 75.0


def test_fixed_assumptions_use_the_training_window_or_the_config(tmp_path):
    from pce68.model.forecast import fixed_assumptions

    days = pd.date_range("2026-01-01", "2026-01-10")
    pd.DataFrame({"day": days.date, "gas_mibgas_es": np.arange(10.0),
                  "co2_eur_t": 10 * np.arange(10.0)}).to_parquet(tmp_path / "fuels.parquet")
    hours = pd.date_range("2026-01-01", "2026-01-10 23:00", freq="h", tz="UTC")
    pd.DataFrame({"timestamp_utc": hours, "pumped_consumption": -hours.day.to_numpy(float)}).to_parquet(
        tmp_path / "fundamentals.parquet")
    none = {"gas_eur_mwh": None, "co2_eur_t": None, "pumped_consumption_mw": None}
    start = pd.Timestamp("2026-01-03", tz="UTC")
    # from 03/01 to the end of the data: days 3..10 -> values 2..9
    assert fixed_assumptions(tmp_path, start, none) == (5.5, 55.0, -6.5)
    # 03/01 to 05/01 included: values 2, 3, 4; pumping of days 3, 4, 5
    assert fixed_assumptions(tmp_path, start, none, pd.Timestamp("2026-01-05", tz="UTC")) == (3.0, 30.0, -4.0)
    # a value given in the config wins
    given = {"gas_eur_mwh": 40.0, "co2_eur_t": None, "pumped_consumption_mw": -300.0}
    assert fixed_assumptions(tmp_path, start, given) == (40.0, 55.0, -300.0)


def test_select_case_defaults_to_the_first_and_refuses_unknown_names():
    import pytest

    from pce68.model.forecast import select_case

    cfg = {"cases": [{"name": "base_case", "file": "a.xlsx"}, {"name": "high_gas", "file": "b.xlsx"}]}
    assert select_case(cfg)["file"] == "a.xlsx"
    assert select_case(cfg, "high_gas")["file"] == "b.xlsx"
    with pytest.raises(ValueError, match="unknown forecast case"):
        select_case(cfg, "other")
    with pytest.raises(ValueError, match="empty"):
        select_case({"cases": []})


def balanced_forecast(days=("2027-06-01", "2027-06-02", "2028-06-01", "2028-06-02")) -> pd.DataFrame:
    """Forecast table (as read_forecast returns it) whose hourly balance closes exactly."""
    hours = pd.DatetimeIndex([h for d in days for h in pd.date_range(d, periods=24, freq="h")])
    df = pd.DataFrame({c: np.zeros(len(hours)) for c in FILE_COLUMNS[1:]})
    df.insert(0, "FechaLocal", hours)
    df["NUCLEAR_ES"], df["DEMANDA_ES"] = 10000.0, -10000.0
    return df


def test_implied_storage_is_zero_when_the_balance_closes():
    from pce68.model.forecast import hourly_balance, implied_storage

    df = balanced_forecast()
    assert (hourly_balance(df) == 0).all()
    t = implied_storage(df, durations_h=(2, 4)).set_index("year")
    assert list(t.index) == [2027, 2028]
    assert (t["deficit_gwh_day"] == 0).all() and (t["implied_gw_2h"] == 0).all()
    assert t["evening_share_pct"].isna().all()           # no deficit: no share
    assert t["note"].str.contains("UPPER BOUND").all()


def test_implied_storage_from_a_known_deficit():
    from pce68.model.forecast import embedded_storage_gw, implied_storage

    df = balanced_forecast()
    h, y = df["FechaLocal"].dt.hour, df["FechaLocal"].dt.year
    in_2028 = y == 2028
    df.loc[in_2028 & h.isin([19, 20]), "DEMANDA_ES"] = -11000.0   # 2 x 1 GWh in the evening
    df.loc[in_2028 & (h == 3), "DEMANDA_ES"] = -12000.0           # 2 GWh at night
    df.loc[in_2028 & (h == 13), "NUCLEAR_ES"] = 30000.0           # a surplus does not count
    df.loc[in_2028 & (h == 23), ["DEMANDA_ES", "IMPORT_ES"]] = [-11000.0, 1000.0]  # imports are supply
    t = implied_storage(df, durations_h=(2, 4), evening_hours=(18, 23)).set_index("year")
    assert t.loc[2028, "deficit_gwh_day"] == 4.0                   # 4 GWh each day, mean over 2 days
    assert t.loc[2028, "implied_gw_2h"] == 2.0 and t.loc[2028, "implied_gw_4h"] == 1.0
    assert t.loc[2028, "evening_share_pct"] == 50.0
    assert t.loc[2027, "implied_gw_2h"] == 0.0
    b = embedded_storage_gw("estimated", df, 4.0)
    assert b.to_dict() == {2027: 0.0, 2028: 1.0}
    assert embedded_storage_gw("none", df, 2.0).to_dict() == {2027: 0.0, 2028: 0.0}


def test_embedded_storage_manual_needs_every_year():
    import pytest

    from pce68.model.forecast import embedded_storage_gw

    df = balanced_forecast()
    assert embedded_storage_gw("manual", df, 2.0, {2027: 1.5, 2028: 3}).to_dict() == {2027: 1.5, 2028: 3.0}
    with pytest.raises(ValueError, match="A FOURNIR"):
        embedded_storage_gw("manual", df, 2.0, {2027: 1.5, 2028: None})
    with pytest.raises(ValueError, match="unknown embedded storage mode"):
        embedded_storage_gw("other", df, 2.0)
