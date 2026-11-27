import numpy as np
import pytest

from pce68.dispatch.battery import Battery
from pce68.dispatch.equilibrium import (
    exact_equilibrium,
    fleet_equilibrium,
    marginal_prices,
    segments,
)
from pce68.dispatch.lp import plan_lp

BAT = Battery(duration_hours=2, round_trip_efficiency=0.85, max_cycles_per_year=365)


def days(n=4):
    """Hourly prices: cheap from 10 to 15 h, expensive from 19 to 22 h."""
    h = np.arange(24)
    p = np.where((h >= 10) & (h < 15), 20.0, np.where((h >= 19) & (h < 22), 120.0, 60.0))
    return np.tile(p, n)


def test_without_response_it_is_the_price_taker_plan():
    p0, h = days(), np.ones(96)
    eq = fleet_equilibrium(p0, h, lambda d: np.zeros_like(d), 1000.0, BAT, cycles=4.0, iterations=1)
    _, profile, _ = plan_lp(p0, h, BAT, 4.0)
    np.testing.assert_allclose(eq.d_mw, 1000.0 * profile, atol=1e-6)
    np.testing.assert_allclose(eq.price, p0)


def test_the_response_narrows_the_spread_and_the_plan_is_feasible():
    p0, h = days(), np.ones(96)
    slope = 0.01  # €/MWh per net MW: 1000 MW move the price by 10 €/MWh
    ev = lambda d: slope * d  # noqa: E731
    eq = fleet_equilibrium(p0, h, ev, 5000.0, BAT, cycles=4.0, iterations=40)
    assert np.abs(eq.d_mw).max() <= 5000.0 + 1e-6                     # power
    assert -eq.d_mw[eq.d_mw < 0].sum() <= 4.0 * 2 * 5000.0 + 1e-6      # cycles: discharge <= cycles * D * X
    charging = eq.d_mw > 0
    assert eq.price[charging].mean() > p0[charging].mean()             # charging raises the price
    discharging = eq.d_mw < 0
    assert eq.price[discharging].mean() < p0[discharging].mean()       # discharging lowers it
    # the spread between charging and discharging times narrows
    assert (eq.price[eq.d_mw < 0].mean() - eq.price[eq.d_mw > 0].mean()
            < p0[eq.d_mw < 0].mean() - p0[eq.d_mw > 0].mean())
    assert eq.gap_rel < 0.05                                           # approximate equilibrium
    assert eq.revenue_eur == pytest.approx(-(eq.d_mw * eq.price).sum())


def test_more_response_less_revenue():
    p0, h = days(), np.ones(96)
    rev = [fleet_equilibrium(p0, h, lambda d, s=s: s * d, 5000.0, BAT, 4.0, iterations=30).revenue_eur
           for s in (0.0, 0.005, 0.02)]
    assert rev[0] > rev[1] > rev[2] > 0


def test_exact_without_response_is_the_price_taker_plan():
    p0, h = days(), np.ones(96)
    widths, midpoints = segments(5000.0, 1000.0)
    pc, pd_ = marginal_prices(p0, lambda d: np.zeros_like(d), midpoints)
    d, _ = exact_equilibrium(p0, h, pc, pd_, widths, BAT, cycles=4.0)
    margin, _, _ = plan_lp(p0, h, BAT, 4.0)
    assert -(d * p0 * h).sum() == pytest.approx(5000.0 * margin, rel=1e-6)


def test_exact_matches_successive_averages_in_the_linear_case():
    p0, h = days(), np.ones(96)
    ev = lambda d: 0.01 * d  # noqa: E731
    widths, midpoints = segments(5000.0, 100.0)  # thin tranches: the linear response is well approximated
    pc, pd_ = marginal_prices(p0, ev, midpoints)
    d, _ = exact_equilibrium(p0, h, pc, pd_, widths, BAT, cycles=4.0)
    iterative = fleet_equilibrium(p0, h, ev, 5000.0, BAT, 4.0, iterations=300)
    revenue = -(d * (p0 + ev(d)) * h).sum()
    assert revenue == pytest.approx(iterative.revenue_eur, rel=0.03)
    assert np.abs(d - iterative.d_mw).max() < 0.1 * 5000.0
    assert np.abs(d).max() <= 5000.0 + 1e-6
    assert -d[d < 0].sum() <= 4.0 * 2 * 5000.0 + 1e-6   # cycle budget
    # it is an equilibrium: no battery gains noticeably by changing plan at the price the fleet leaves
    price = p0 + ev(d)
    best = 5000.0 * plan_lp(price, h, BAT, 4.0)[0]
    assert (best - (-(d * price * h).sum())) / best < 0.05


def test_monthly_equilibrium_matches_one_lp_per_month():
    from pce68.dispatch.equilibrium import monthly_equilibrium

    p0, h = days(4), np.ones(96)
    months = np.repeat(["2027-01", "2027-02"], 48)
    day = np.repeat(np.arange(4), 24)
    ev = lambda d: 0.01 * d  # noqa: E731
    fleets = {"flat": np.array([3000.0, 3000.0]), "path": np.array([1000.0, 4000.0]), "none": np.zeros(2)}
    res, pt, diag = monthly_equilibrium(p0, h, months, day, lambda idx: ev, fleets, 500.0, BAT)
    # constant fleet: the same as calling exact_equilibrium month by month
    for k, m in enumerate(("2027-01", "2027-02")):
        idx = np.flatnonzero(months == m)
        widths, midpoints = segments(3000.0, 500.0)
        pc, pd_ = marginal_prices(p0[idx], ev, midpoints)
        d, _ = exact_equilibrium(p0[idx], h[idx], pc, pd_, widths, BAT, cycles=365 * 2 / 365)
        np.testing.assert_allclose(res["flat"][0][idx], d, atol=1e-6)
        # trajectory: the power of each month is respected
        assert np.abs(res["path"][0][idx]).max() <= fleets["path"][k] + 1e-6
    np.testing.assert_allclose(res["path"][1], p0 + ev(res["path"][0]))
    assert not res["none"][0].any() and np.array_equal(res["none"][1], p0)
    # price-taker plan of 1 MW, and diagnostics per (month, fleet) with the gap in €/MW/day
    assert np.abs(pt).max() <= 1 + 1e-9 and pt.any()
    assert len(diag) == 6 and set(diag["fleet"]) == set(fleets)
    row = diag[(diag["fleet"] == "path") & (diag["month"] == "2027-02")].iloc[0]
    assert row["installed_mw"] == 4000.0
    assert row["gap_eur_mw_day"] == pytest.approx((row["best_revenue_eur"] - row["revenue_eur"]) / 4000 / 2)
    with pytest.raises(ValueError):
        monthly_equilibrium(p0, h, months, day, lambda idx: ev, {"bad": np.ones(3)}, 500.0, BAT)


def test_daily_horizon_is_one_lp_per_day_and_earns_less_than_the_month():
    from pce68.dispatch.equilibrium import monthly_equilibrium

    # four days with different spreads: over a month, the cycles can move to the best days
    p0 = days(4) * np.repeat([0.5, 1.0, 1.5, 2.0], 24)
    h, months, day = np.ones(96), np.repeat(["2027-01", "2027-02"], 48), np.repeat(np.arange(4), 24)
    ev = lambda d: 0.01 * d  # noqa: E731
    fleets = {"flat": np.array([3000.0, 3000.0])}
    res, pt, diag = monthly_equilibrium(p0, h, months, day, lambda idx: ev, fleets, 500.0, BAT, horizon="day")
    # the same as treating each day as its own month
    ref, pt_ref, _ = monthly_equilibrium(p0, h, day.astype(str), day, lambda idx: ev,
                                         {"flat": np.full(4, 3000.0)}, 500.0, BAT)
    np.testing.assert_allclose(res["flat"][0], ref["flat"][0], atol=1e-6)
    np.testing.assert_allclose(pt, pt_ref, atol=1e-9)
    # diagnostics stay per month
    assert list(diag["month"]) == ["2027-01", "2027-02"]
    # knowing only the next day cannot earn more than knowing the month (price taker)
    _, pt_month, _ = monthly_equilibrium(p0, h, months, day, lambda idx: ev, fleets, 500.0, BAT)
    assert -(pt * p0).sum() <= -(pt_month * p0).sum() + 1e-6
    with pytest.raises(ValueError, match="horizon"):
        monthly_equilibrium(p0, h, months, day, lambda idx: ev, fleets, 500.0, BAT, horizon="week")
