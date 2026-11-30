import numpy as np
import pytest

from pce68.economics import (
    annualised_cost,
    annuity_factor,
    break_even_gw,
    marginal_revenue,
    npv_1mw,
    require,
)


def test_require_names_the_missing_parameters():
    require(a=1, b=0.0)
    with pytest.raises(ValueError, match="capex_eur_kw.*A FOURNIR"):
        require(capex_eur_kw=None, rate=0.07)


def test_annuity_factor():
    assert annuity_factor(0.0, 10) == pytest.approx(0.1)
    # 1 repaid by 10 yearly payments at 7 %: the payments are worth exactly 1 today
    f = annuity_factor(0.07, 10)
    assert sum(f / 1.07 ** t for t in range(1, 11)) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        annuity_factor(None, 10)
    with pytest.raises(ValueError):
        annuity_factor(0.07, 0)


def test_annualised_cost_in_keur_per_mw_year():
    # 500 €/kW = 500 k€/MW over 10 years at 0 %: 50 k€/MW/year, plus 10 €/kW/year of fixed O&M
    assert annualised_cost(500.0, 10.0, 0.0, 10) == pytest.approx(60.0)
    with pytest.raises(ValueError, match="fixed_om"):
        annualised_cost(500.0, None, 0.07, 10)


def test_marginal_revenue_from_average_revenue():
    # R(X) = 100 - 5 X  ->  T(X) = 100 X - 5 X^2, marginal = 100 - 5 (X1 + X2)
    gw = np.array([4.0, 1.0, 2.0])  # unsorted on purpose
    m = marginal_revenue(gw, 100 - 5 * gw)
    np.testing.assert_allclose(m["gw_to"], [1, 2, 4])
    np.testing.assert_allclose(m["gw_from"], [0, 1, 2])
    np.testing.assert_allclose(m["marginal_revenue"], [95.0, 85.0, 70.0])
    # below the average revenue as soon as the fleet cannibalises itself
    assert (m["marginal_revenue"].to_numpy()[1:] < (100 - 5 * np.array([2.0, 4.0]))).all()
    with pytest.raises(ValueError):
        marginal_revenue([0.0, 1.0], [1.0, 1.0])


def test_break_even_cases():
    gw, rev = [1, 2, 4], [90.0, 70.0, 30.0]
    x, status = break_even_gw(gw, rev, 50.0)
    assert status == "crossing" and x == pytest.approx(3.0)
    assert break_even_gw(gw, rev, 20.0)[1] == "above" and np.isnan(break_even_gw(gw, rev, 20.0)[0])
    assert break_even_gw(gw, rev, 95.0) == (1.0, "below")


def test_npv_simple_case_and_truncation():
    revenue = {2027: 100.0, 2028: 100.0}
    # capex 150, two years of 100 - 10 at 0 %: NPV = -150 + 180 = 30
    assert npv_1mw(2027, revenue, 150.0, 10.0, 0.0, 2, 0.0) == pytest.approx((30.0, 2))
    # a 4-year life with no revenue after 2028: truncated to the 2 forecast years
    assert npv_1mw(2027, revenue, 150.0, 10.0, 0.0, 4, 0.0)[1] == 2
    # with a revenue after the forecast (in €/MW/day): 4 years counted
    v, n = npv_1mw(2027, revenue, 150.0, 10.0, 0.0, 4, 0.0, revenue_after_eur_mw_day=100.0)
    assert n == 4 and v == pytest.approx(-150 + 2 * 90 + 2 * (36.5 - 10))


def test_npv_discounting_degradation_and_reference_year():
    revenue = {y: 100.0 for y in range(2027, 2041)}
    v0, _ = npv_1mw(2030, revenue, 0.0, 0.0, 0.10, 1, 0.0)
    assert v0 == pytest.approx(100 / 1.10)                     # cash flow at the end of the first year
    v_ref, _ = npv_1mw(2030, revenue, 0.0, 0.0, 0.10, 1, 0.0, reference_year=2027)
    assert v_ref == pytest.approx(v0 / 1.10 ** 3)               # brought back to 2027
    v_deg, _ = npv_1mw(2030, revenue, 0.0, 0.0, 0.0, 2, 0.5)
    assert v_deg == pytest.approx(100 + 50)                     # second year loses half
    with pytest.raises(ValueError, match="degradation"):
        npv_1mw(2030, revenue, 100.0, 10.0, 0.07, 15, None)


def test_marginal_revenue_from_a_base_already_in_the_forecast():
    # B = 2 GW already earn 10 per MW (price taker on the forecast); a constant R(X) = 10 adds 10 per MW
    m = marginal_revenue([3.0, 5.0], [10.0, 10.0], base_gw=2.0, base_revenue=10.0)
    np.testing.assert_allclose(m["marginal_revenue"], [10.0, 10.0])
    assert m["gw_from"].tolist() == [2.0, 3.0]
    with pytest.raises(ValueError, match="above the base"):
        marginal_revenue([1.0, 5.0], [10.0, 9.0], base_gw=2.0, base_revenue=10.0)


def test_max_supportable_cost_is_the_present_value_of_the_revenues():
    from pce68.economics import max_supportable_cost

    rev = {y: 100.0 for y in range(2027, 2041)}
    # no discounting: 10 years x 100
    assert max_supportable_cost(2027, rev, 0.0, 10) == (pytest.approx(1000.0), 10)
    # commissioned in 2035 for 10 years: only 2035-2040 are in the forecast (truncated, 6 years)
    assert max_supportable_cost(2035, rev, 0.0, 10) == (pytest.approx(600.0), 6)
    # 10 %, 2 years, revenues at the end of each year
    v, n = max_supportable_cost(2027, rev, 0.1, 2)
    assert v == pytest.approx(100 / 1.1 + 100 / 1.1 ** 2) and n == 2
    # degradation lowers later years
    v, n = max_supportable_cost(2027, rev, 0.0, 3, degradation=0.5)
    assert n == 3 and v == pytest.approx(100 + 50 + 25)
    # a year of life not computed (NaN: fleet already in the forecast) makes it undefined, not shorter;
    # a NaN outside the life does not matter
    assert max_supportable_cost(2027, {**rev, 2028: float("nan")}, 0.0, 3)[1] == 0
    assert np.isnan(max_supportable_cost(2027, {**rev, 2028: float("nan")}, 0.0, 3)[0])
    assert np.isnan(max_supportable_cost(2027, {**rev, 2029: None}, 0.0, 3)[0])
    assert max_supportable_cost(2027, {**rev, 2035: float("nan")}, 0.0, 3) == (pytest.approx(300.0), 3)
    assert np.isnan(max_supportable_cost(2027, {2027: float("nan")}, 0.0, 3)[0])
    # commissioned after the last year computed: nothing covered, NaN rather than 0
    assert max_supportable_cost(2030, {2027: 100.0}, 0.0, 3)[1] == 0
    assert np.isnan(max_supportable_cost(2030, {2027: 100.0}, 0.0, 3)[0])


def test_pv_cost_adds_the_discounted_fixed_costs():
    from pce68.economics import pv_cost

    assert pv_cost(300.0, 10.0, 0.0, 10) == pytest.approx(400.0)
    assert pv_cost(300.0, 10.0, 0.07, 10) == pytest.approx(300 + sum(10 / 1.07 ** t for t in range(1, 11)))
    with pytest.raises(ValueError, match="capex"):
        pv_cost(None, 10.0, 0.07, 10)


def test_cost_band_spans_the_discount_rates():
    from pce68.economics import cost_band, pv_cost

    lo, hi = cost_band(300.0, 10.0, [0.05, 0.09], 15)
    assert lo == pytest.approx(pv_cost(300.0, 10.0, 0.09, 15))
    assert hi == pytest.approx(pv_cost(300.0, 10.0, 0.05, 15))
    assert cost_band(300.0, 0.0, [0.05, 0.09], 15) == (300.0, 300.0)
