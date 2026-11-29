import numpy as np
import pytest

from pce68.scenarios import constant_by_month, month_time, trajectory_by_month, year_end_points

MONTHS_2027 = [f"2027-{m:02d}" for m in range(1, 13)]


def test_year_end_points_skip_null_years():
    x, gw = year_end_points({2026: 1.0, 2027: None, 2028: 5.0})
    np.testing.assert_allclose(x, [2027.0, 2029.0])
    np.testing.assert_allclose(gw, [1.0, 5.0])


def test_month_time_is_the_middle_of_the_month():
    np.testing.assert_allclose(month_time(["2027-01", "2027-12"]), [2027 + 0.5 / 12, 2027 + 11.5 / 12])


def test_linear_interpolation_between_year_ends():
    gw = trajectory_by_month({2026: 2.0, 2027: 14.0}, MONTHS_2027)
    # from 2 GW on 31/12/2026 to 14 GW on 31/12/2027: +1 GW per month, taken at mid-month
    np.testing.assert_allclose(gw, 2.0 + np.arange(12) + 0.5)
    assert gw.min() > 2.0 and gw.max() < 14.0


def test_null_years_are_interpolated_over():
    full = trajectory_by_month({2026: 2.0, 2027: 6.0, 2028: 10.0}, MONTHS_2027)
    gap = trajectory_by_month({2026: 2.0, 2027: None, 2028: 10.0}, MONTHS_2027)
    np.testing.assert_allclose(full, gap)


def test_no_extrapolation_before_the_first_year_end():
    with pytest.raises(ValueError, match="outside the trajectory"):
        trajectory_by_month({2027: 2.0, 2028: 5.0}, MONTHS_2027)  # 2027 needs the end of 2026


@pytest.mark.parametrize("values", [{}, {2027: 5.0}, {2026: None, 2027: 5.0}, {2026: 1.0, 2027: -2.0}])
def test_invalid_trajectories_are_refused(values):
    with pytest.raises(ValueError):
        trajectory_by_month(values, MONTHS_2027)


def test_power_above_the_learned_response_is_refused():
    with pytest.raises(ValueError, match="largest power"):
        trajectory_by_month({2026: 10.0, 2027: 20.0}, MONTHS_2027, max_gw=17.0)
    with pytest.raises(ValueError, match="largest power"):
        constant_by_month(17.5, MONTHS_2027, max_gw=17.0)
    np.testing.assert_allclose(constant_by_month(7.5, MONTHS_2027, max_gw=17.0), np.full(12, 7.5))


def test_yearly_values_repeated_over_the_months():
    from pce68.scenarios import yearly_by_month

    np.testing.assert_allclose(yearly_by_month({2027: 1.0, 2028: 2.5}, ["2027-12", "2028-01"]), [1.0, 2.5])
    with pytest.raises(ValueError, match="no value"):
        yearly_by_month({2027: 1.0}, ["2028-01"])


def test_only_what_is_not_in_the_forecast_is_added():
    from pce68.scenarios import added_by_month

    added, already = added_by_month([5.0, 5.0, 1.0, 2.0], [0.0, 2.0, 2.0, 2.0])
    np.testing.assert_allclose(added, [5.0, 3.0, 0.0, 0.0])
    assert already.tolist() == [False, False, True, True]   # X <= B: already in the forecast
    with pytest.raises(ValueError):
        added_by_month([5.0], [-1.0])


def test_months_already_in_the_forecast_are_not_computed():
    """X <= B(t): the month gets no fleet, no LP, and the price stays the forecast's."""
    from pce68.dispatch.battery import Battery
    from pce68.dispatch.equilibrium import monthly_equilibrium
    from pce68.scenarios import added_by_month

    hours = np.arange(48)
    p0 = np.where(hours % 24 < 12, 20.0, 100.0)
    months = np.repeat(["2027-01", "2027-02"], 24)
    days = np.repeat([1, 2], 24)
    added, already = added_by_month([1.0, 1.0], [0.0, 2.0])  # 1 GW in total; 2 GW already in February
    bat = Battery(duration_hours=2, round_trip_efficiency=0.85, max_cycles_per_year=365)
    res, _, diag = monthly_equilibrium(p0, np.ones(48), months, days, lambda idx: (lambda d: 0.001 * d),
                                       {"1": added * 1000}, 250.0, bat)
    d, price = res["1"]
    assert np.abs(d[:24]).sum() > 0 and (d[24:] == 0).all()
    np.testing.assert_allclose(price[24:], p0[24:])
    feb = diag[diag["month"] == "2027-02"].iloc[0]
    assert already.tolist() == [False, True] and feb["installed_mw"] == 0 and feb["revenue_eur"] == 0
