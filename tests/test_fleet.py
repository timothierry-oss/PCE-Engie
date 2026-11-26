from datetime import date

import numpy as np
import pytest

from pce68.data.curves import parse_curves, prices
from pce68.dispatch.battery import Battery, optimal_cycle
from pce68.dispatch.fleet import cycle, dispatch

BAT = Battery(duration_hours=2, round_trip_efficiency=0.8, max_cycles_per_year=365)


def curva_pbc(day: date, demand_mw: list[float]) -> str:
    """A 24 h day: supply in steps of 1000 MW at 0, 10, 20... €/MWh and inelastic demand."""
    header = f"OMIE;;;{day:%d/%m/%Y};\n\nPeriodo;Fecha;Pais;Unidad;Tipo;Potencia;Precio;OC;Tipologia;\n"
    lines = []
    for k, dem in enumerate(demand_mw, start=1):
        lines += [f"{k};{day:%d/%m/%Y};MI;;V;1000,0;{10 * i},00;O;S;" for i in range(10)]
        lines.append(f"{k};{day:%d/%m/%Y};MI;;C;{dem:.1f};4000,00;O;S;".replace(".", ","))
    return header + "\n".join(lines) + "\n"


# trough at midday (demand 1500 MW -> 10 €/MWh), evening peak (6500 MW -> 60 €/MWh)
DEMAND = [3500.0] * 10 + [1500.0] * 6 + [3500.0] * 3 + [6500.0] * 3 + [3500.0] * 2


def test_cycle_has_the_battery_margin_and_a_consistent_profile():
    p = np.array([30, 10, 5, 5, 20, 60, 80, 70, 30], float)
    h = np.ones_like(p)
    margin, profile = cycle(p, h, BAT)
    assert margin == pytest.approx(optimal_cycle(p, h, BAT))
    assert profile.max() <= 1 + 1e-9 and profile.min() >= -1 - 1e-9
    assert profile[profile > 0].sum() == pytest.approx(2 / 0.8)  # buys E/efficiency
    assert -profile[profile < 0].sum() == pytest.approx(2)  # sells E
    assert np.flatnonzero(profile > 0).max() < np.flatnonzero(profile < 0).min()  # charges first


def test_cycle_without_profit_moves_nothing():
    margin, profile = cycle(np.full(6, 40.0), np.ones(6), BAT)
    assert margin == 0 and not profile.any()


def test_dispatch_charges_in_the_trough_discharges_at_the_peak_and_narrows_the_spread():
    c = parse_curves(curva_pbc(date(2025, 5, 15), DEMAND))
    base = prices(c)["price_eur_mwh"].to_numpy()
    assert base[12] == 10 and base[20] == 60

    r = dispatch(c, 1000, BAT, step_mw=250)
    d = r["delta_mw"].to_numpy()
    assert (d[10:16] >= 0).all() and d[10:16].sum() > 0  # charges at midday
    assert (d[19:22] <= 0).all() and d[19:22].sum() < 0  # discharges at the peak
    assert d[d > 0].sum() * 0.8 == pytest.approx(-d[d < 0].sum())  # energy balance
    p = r["price_eur_mwh"].to_numpy()
    assert p[19:22].max() <= base[19:22].max() and p[10:16].min() >= base[10:16].min()
    assert sum(r.attrs["active_mw"].values()) == 1000


def test_dispatch_without_fleet_leaves_the_base_price():
    c = parse_curves(curva_pbc(date(2025, 5, 15), DEMAND))
    r = dispatch(c, 0, BAT, step_mw=100)
    assert not r["delta_mw"].any()
    assert np.array_equal(r["price_eur_mwh"].to_numpy(), prices(c)["price_eur_mwh"].to_numpy())
