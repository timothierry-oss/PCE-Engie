"""Profitability of a MW of battery: annualised cost, average and marginal revenue, break-even, NPV.

Units: revenues in k€/MW/year (pce68.units), costs in €/kW = k€/MW (capex) and €/kW/year = k€/MW/year
(fixed O&M). Every cost parameter comes from config economics and is null until a source is given: the
functions refuse None with a clear message (`require`), they never fill a default.

Two revenues per MW, both from the same equilibrium runs (scripts/14_lp_forecast.py, constant GW grid):

* AVERAGE revenue R(X): what each MW earns when X GW are installed in total. All batteries see the same
  price, so a new MW added to a fleet of X GW earns about R(X). The break-even on R(X) is where investors
  of a small share of the fleet (like ENGIE) stop building: the "free-entry" threshold.
* MARGINAL revenue (T(X2) - T(X1)) / (X2 - X1), with T(X) = R(X) X the fleet's total revenue: what the system
  (or an owner of the whole fleet) gains by adding a MW, net of what this MW takes from the batteries already
  installed. It is lower than R(X); its break-even gives the fleet size that maximises the fleets' total net
  value, not the size the market will reach.

NPV of 1 MW commissioned in year Y (`npv_1mw`): capex at the start of Y, then for each year of life a cash
flow revenue x (1 - degradation)^age - fixed O&M at the end of the year, discounted at the real rate. Years
after the last forecast year: revenue_after (€/MW/day converted) if given, otherwise the NPV is TRUNCATED at
the end of the forecast (it then undervalues late commissioning years) and the number of years used is
returned so that the outputs can say so. NPVs of different commissioning years are compared after
discounting them to the same reference year.

MAXIMUM SUPPORTABLE COST (`max_supportable_cost`, phase 5.4): without costs, the question is inverted. The
present value, at the start of the commissioning year, of the revenues of 1 MW is exactly the largest total
cost (capex + present value of the fixed costs) it can bear and still break even. ENGIE only has to compare it
with its own costs (`pv_cost` puts a published capex + fixed O&M on the same footing). Discount rate,
lifetime and degradation come from config economics.calculation_grid: CALCULATION ASSUMPTIONS, not data.
Revenues stop at the end of the forecast (2040): the years of life actually covered are returned. If a year
of life inside the forecast has no computed revenue (NaN, e.g. a fleet already in the forecast that year), the
cost is NaN: counting only the other years would compare lives of different lengths across variants.

With batteries already in the forecast (B GW), the marginal revenue starts at B, not at 0: at B GW the
forecast price is the equilibrium price and a MW earns the price-taker revenue on it (`marginal_revenue` base
point). The total revenue T(X) = R(X) X then assumes that the batteries already in the forecast earn the same
revenue per MW as the added ones (they see the same prices): an ASSUMPTION.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pce68.units import eur_mw_day_to_keur_mw_year

MISSING = "A FOURNIR (ENGIE ou source publiée)"


def require(**params) -> None:
    """Stops with a clear message if any parameter is None (missing in config economics)."""
    missing = [k for k, v in params.items() if v is None]
    if missing:
        raise ValueError(f"missing parameters in config economics: {', '.join(missing)} ({MISSING})")


def annuity_factor(rate: float, years: int) -> float:
    """Capital recovery factor: the constant yearly payment that repays 1 over `years` at `rate`."""
    require(rate=rate, years=years)
    if years <= 0:
        raise ValueError("the lifetime must be positive")
    if rate == 0:
        return 1.0 / years
    return rate / (1 - (1 + rate) ** -years)


def annualised_cost(capex_eur_kw: float, fixed_om_eur_kw_year: float, rate: float, years: int) -> float:
    """Annualised cost of 1 MW in k€/MW/year: capex x annuity factor + fixed O&M."""
    require(capex_eur_kw=capex_eur_kw, fixed_om_eur_kw_year=fixed_om_eur_kw_year)
    return capex_eur_kw * annuity_factor(rate, years) + fixed_om_eur_kw_year


def marginal_revenue(gw, revenue_per_mw, base_gw: float = 0.0, base_revenue: float = 0.0) -> pd.DataFrame:
    """Marginal revenue between consecutive powers of a grid (sorted), from the average revenue per MW.

    `gw`: installed powers (GW, > base_gw); `revenue_per_mw`: average revenue R(X) at each power (any unit per
    MW). The first segment starts at `base_gw`: 0 by default, where the fleet earns nothing, so its marginal
    revenue is R(X1); with B GW already in the forecast, at B where each MW earns `base_revenue` (see the
    header). Returns gw_from, gw_to, gw_mid and marginal_revenue (same unit as `revenue_per_mw`).
    """
    x = np.asarray(gw, float)
    r = np.asarray(revenue_per_mw, float)
    order = np.argsort(x)
    x, r = x[order], r[order]
    if (x <= base_gw).any() or len(np.unique(x)) != len(x):
        raise ValueError("powers must be above the base power and distinct")
    total = r * x
    x0 = np.concatenate([[float(base_gw)], x[:-1]])
    t0 = np.concatenate([[float(base_gw) * float(base_revenue)], total[:-1]])
    return pd.DataFrame({"gw_from": x0, "gw_to": x, "gw_mid": (x0 + x) / 2,
                         "marginal_revenue": (total - t0) / (x - x0)})


def break_even_gw(gw, revenue, cost: float) -> tuple[float, str]:
    """Installed GW where a revenue curve, decreasing with the GW, falls to `cost` (linear interpolation).

    Returns (GW, status): status "crossing" (GW found), "above" (revenue still above the cost at the largest
    power: break-even beyond the grid, GW = NaN) or "below" (already below the cost at the smallest power:
    GW = the smallest power, an upper bound).
    """
    x = np.asarray(gw, float)
    r = np.asarray(revenue, float)
    order = np.argsort(x)
    x, r = x[order], r[order]
    above = r >= cost
    if above.all():
        return float("nan"), "above"
    if not above[0]:
        return float(x[0]), "below"
    i = int(np.flatnonzero(~above)[0])  # first point below the cost; the one before is above
    x1, x2, r1, r2 = x[i - 1], x[i], r[i - 1], r[i]
    return float(x1 + (r1 - cost) * (x2 - x1) / (r1 - r2)), "crossing"


def npv_1mw(install_year: int, revenue_keur_mw_year: dict, capex_eur_kw: float, fixed_om_eur_kw_year: float,
            rate: float, lifetime: int, degradation: float, revenue_after_eur_mw_day: float | None = None,
            reference_year: int | None = None) -> tuple[float, int]:
    """NPV (k€/MW) of 1 MW commissioned at the start of `install_year`, and the number of years counted.

    `revenue_keur_mw_year`: {year: revenue per MW in that year (k€/MW/year)}, e.g. along a trajectory. Years
    after the last one use `revenue_after_eur_mw_day` if given; otherwise they are dropped (truncated NPV).
    The NPV is discounted to the start of `reference_year` (default: `install_year`).
    """
    require(capex_eur_kw=capex_eur_kw, fixed_om_eur_kw_year=fixed_om_eur_kw_year, rate=rate,
            lifetime=lifetime, degradation=degradation)
    last = max(revenue_keur_mw_year)
    value, counted = -float(capex_eur_kw), 0
    for age in range(int(lifetime)):
        year = install_year + age
        if year in revenue_keur_mw_year:
            revenue = float(revenue_keur_mw_year[year])
        elif year > last and revenue_after_eur_mw_day is not None:
            revenue = float(eur_mw_day_to_keur_mw_year(revenue_after_eur_mw_day))
        else:
            continue
        cash = revenue * (1 - degradation) ** age - fixed_om_eur_kw_year
        value += cash / (1 + rate) ** (age + 1)
        counted += 1
    ref = install_year if reference_year is None else reference_year
    return value / (1 + rate) ** (install_year - ref), counted


def max_supportable_cost(install_year: int, revenue_keur_mw_year: dict, rate: float, lifetime: int,
                         degradation: float = 0.0, revenue_after_eur_mw_day: float | None = None
                         ) -> tuple[float, int]:
    """Largest total cost (k€/MW at the start of `install_year`) that 1 MW commissioned then can bear.

    = present value of its revenues over its life (see the header). Years after the last one given are dropped
    (truncated). Returns (k€/MW, years of life counted); (NaN, 0) if no year of its life has a revenue, or if
    a year of its life is given without a finite revenue (None or NaN: not computed, e.g. a fleet already in
    the forecast that year): summing only the other years would understate it.
    """
    years = range(int(install_year), int(install_year) + int(lifetime))
    if any(y in revenue_keur_mw_year and (revenue_keur_mw_year[y] is None
                                          or not np.isfinite(revenue_keur_mw_year[y])) for y in years):
        return float("nan"), 0
    rev = {int(y): float(v) for y, v in revenue_keur_mw_year.items() if v is not None and np.isfinite(v)}
    if not rev:
        return float("nan"), 0
    value, counted = npv_1mw(install_year, rev, 0.0, 0.0, rate, lifetime, degradation,
                             revenue_after_eur_mw_day)
    return (value, counted) if counted else (float("nan"), 0)


def pv_cost(capex_eur_kw: float, fixed_om_eur_kw_year: float, rate: float, lifetime: int) -> float:
    """Total cost of 1 MW at commissioning (k€/MW): capex + present value of the fixed O&M over its life."""
    require(capex_eur_kw=capex_eur_kw, fixed_om_eur_kw_year=fixed_om_eur_kw_year)
    return float(capex_eur_kw) + float(fixed_om_eur_kw_year) / annuity_factor(rate, int(lifetime))


def cost_band(capex_eur_kw: float, fixed_om_eur_kw_year: float, rates, lifetime: int) -> tuple[float, float]:
    """Lowest and highest `pv_cost` of a published cost over the discount `rates` (k€/MW at commissioning)."""
    values = [pv_cost(capex_eur_kw, fixed_om_eur_kw_year, r, lifetime) for r in rates]
    return min(values), max(values)
