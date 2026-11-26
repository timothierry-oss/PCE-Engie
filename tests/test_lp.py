from datetime import date

import numpy as np
import pytest

from pce68.data.curves import parse_curves, prepare, prices
from pce68.dispatch.battery import Battery
from pce68.dispatch.lp import dispatch_lp, plan_lp

BAT = Battery(duration_hours=2, round_trip_efficiency=0.85, max_cycles_per_year=365)


def _rebuild_stored(profile, h, bat, s0):
    c, d = np.clip(profile, 0, None), np.clip(-profile, 0, None)
    return s0 + np.cumsum(bat.round_trip_efficiency * c * h - d * h)


def test_plan_respects_balance_boundaries_bounds_and_budget():
    rng = np.random.default_rng(0)
    p = rng.uniform(-20, 250, 192)  # two days in quarter-hours, with some negative prices
    h = np.full(192, 0.25)
    margin, profile, s = plan_lp(p, h, BAT, cycles=2)
    assert margin > 0
    assert profile.max() <= 1 + 1e-9 and profile.min() >= -1 - 1e-9
    assert s.min() >= -1e-9 and s.max() <= BAT.duration_hours + 1e-9
    assert s[-1] == pytest.approx(1.0)  # 50 % of 2 MWh at the end
    # the returned stored energy follows from the profile: no simultaneous charge and discharge (hidden by it)
    np.testing.assert_allclose(_rebuild_stored(profile, h, BAT, 1.0), s, atol=1e-6)
    assert (np.clip(-profile, 0, None) * h).sum() <= 2 * BAT.duration_hours + 1e-6
    assert margin == pytest.approx(-(profile * p * h).sum())


def test_charges_before_midnight_and_discharges_the_next_day():
    p = np.full(48, 50.0)
    p[23], p[31] = 5.0, 120.0  # 23 h of the first day cheap, 7 h of the second expensive
    margin, profile, _ = plan_lp(p, np.ones(48), BAT, cycles=2)
    assert profile[23] == pytest.approx(1.0) and profile[31] == pytest.approx(-1.0)
    # sells 1 MWh at 120; buys 1 MWh at 5 (stores 0.85) and tops up 0.15 MWh buying at 50
    assert margin == pytest.approx(120 - 5 - 50 * 0.15 / 0.85, abs=1e-6)


def test_cycle_budget_limits_discharge():
    p = np.tile([0.0, 100.0], 24)  # prices that invite cycling every hour
    h = np.ones(48)
    _, profile1, _ = plan_lp(p, h, BAT, cycles=1)
    _, profile5, _ = plan_lp(p, h, BAT, cycles=5)
    discharge = lambda x: (np.clip(-x, 0, None) * h).sum()  # noqa: E731
    assert discharge(profile1) == pytest.approx(BAT.duration_hours)
    assert discharge(profile5) > discharge(profile1)


def test_flat_prices_do_nothing():
    margin, profile, s = plan_lp(np.full(96, 50.0), np.full(96, 0.25), BAT, cycles=1)
    assert margin == pytest.approx(0.0) and not profile.any()
    np.testing.assert_allclose(s, 1.0)


# ── Fleet on synthetic curves (those of tests/test_fleet.py)


def curva_pbc(day: date, demand_mw: list[float]) -> str:
    """A 24 h day: supply in steps of 1000 MW at 0, 10, 20... €/MWh and inelastic demand."""
    header = f"OMIE;;;{day:%d/%m/%Y};\n\nPeriodo;Fecha;Pais;Unidad;Tipo;Potencia;Precio;OC;Tipologia;\n"
    lines = []
    for k, dem in enumerate(demand_mw, start=1):
        lines += [f"{k};{day:%d/%m/%Y};MI;;V;1000,0;{10 * i},00;O;S;" for i in range(10)]
        lines.append(f"{k};{day:%d/%m/%Y};MI;;C;{dem:.1f};4000,00;O;S;".replace(".", ","))
    return header + "\n".join(lines) + "\n"


DEMAND = [3500.0] * 10 + [1500.0] * 6 + [3500.0] * 3 + [6500.0] * 3 + [3500.0] * 2


def test_dispatch_lp_charges_in_the_trough_discharges_at_the_peak():
    c = parse_curves(curva_pbc(date(2025, 5, 15), DEMAND))
    base = prices(c)["price_eur_mwh"].to_numpy()
    r = dispatch_lp(prepare(c), 1000, BAT, step_mw=250, cycles=1)
    d = r["delta_mw"].to_numpy()
    assert (d[10:16] >= 0).all() and d[10:16].sum() > 0  # charges at midday
    assert d[19:22].sum() < 0  # discharges at the peak
    assert 0.85 * d[d > 0].sum() == pytest.approx(-d[d < 0].sum())  # equal boundaries: closed balance
    assert r["stored_mwh"].iloc[-1] == pytest.approx(1000 * 2 * 0.5)
    p = r["price_eur_mwh"].to_numpy()
    assert p[19:22].max() <= base[19:22].max() and p[10:16].min() >= base[10:16].min()
    tranches = r.attrs["tranches"]
    assert len(tranches) == 4 and tranches["active"].all()
    assert r.attrs["plans"].shape == (4, 24)
    # the partial recompute of prices gives the same as recomputing everything with the final delta
    np.testing.assert_array_equal(p, prices(c, r.set_index("timestamp_utc")["delta_mw"])["price_eur_mwh"])


def test_dispatch_lp_without_fleet_leaves_the_base_price():
    c = parse_curves(curva_pbc(date(2025, 5, 15), DEMAND))
    r = dispatch_lp(prepare(c), 0, BAT, step_mw=250, cycles=1)
    assert not r["delta_mw"].any()
    np.testing.assert_array_equal(r["price_eur_mwh"].to_numpy(), prices(c)["price_eur_mwh"].to_numpy())


def test_snapshots_of_a_large_fleet_are_the_smaller_fleets():
    prep = prepare(parse_curves(curva_pbc(date(2025, 5, 15), DEMAND)))
    large = dispatch_lp(prep, 1000, BAT, step_mw=250, cycles=1, snapshots_mw=[500, 1000])
    small = dispatch_lp(prep, 500, BAT, step_mw=250, cycles=1)
    snap = large.attrs["snapshots"][500.0]
    for col in ("delta_mw", "stored_mwh", "price_eur_mwh"):
        np.testing.assert_allclose(snap[col].to_numpy(), small[col].to_numpy())
        np.testing.assert_allclose(large.attrs["snapshots"][1000.0][col].to_numpy(), large[col].to_numpy())
    with pytest.raises(ValueError):
        dispatch_lp(prep, 1000, BAT, step_mw=250, cycles=1, snapshots_mw=[600])
