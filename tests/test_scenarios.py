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
