"""Battery fleet that moves the price: charges in the solar trough and discharges at the peak.

Starts from a day's aggregate curves (pce68.data.curves): charging is added as demand and discharging as
supply, and the price is recomputed where the curves cross.

Assumptions (all open to review, gathered here rather than spread through the code):

* The fleet is split into tranches of `step_mw`. Each tranche, one after the other, sees the prices left by
  the previous ones and runs its best cycle of the day: it charges in the cheapest periods and discharges
  later in the most expensive. It is as if batteries competed: the last ones to arrive go to hours the first
  ones have not flattened yet. With `step_mw` equal to the total power, the whole fleet charges and
  discharges in the same hours, chosen from the prices without batteries (the simplest version).
* A tranche whose best cycle no longer makes money stays idle.
* Same cycle assumptions as pce68.dispatch.battery: perfect foresight, at most one cycle per day, rated
  power, efficiency applied on charging (discharging E MWh requires buying E/efficiency MWh).
* Charging enters as a purchase at the maximum price and discharging as a sale at the minimum price: they
  are always matched (see pce68.data.curves.prices).
* Matched interconnection flows stay fixed, and the other bids do not change: neither pumped hydro nor
  hydro nor solar react to the arrival of batteries. With several GW this exaggerates the batteries' effect
  on the price.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from pce68.data.curves import prices
from pce68.dispatch.battery import Battery

TZ = "Europe/Madrid"


def _allocation(p: np.ndarray, h: np.ndarray, energy: float, expensive: bool) -> np.ndarray:
    """MWh moved by 1 MW in each period to cover `energy` in the most expensive (or cheapest) ones."""
    order = np.argsort(-p if expensive else p, kind="stable")
    taken = np.zeros_like(p)
    taken[order] = np.clip(energy - (np.cumsum(h[order]) - h[order]), 0, h[order])
    return taken


def cycle(p: np.ndarray, h: np.ndarray, bat: Battery) -> tuple[float, np.ndarray]:
    """Best cycle of 1 MW in a day and its power profile on the grid.

    Tries each cut k: charges in [0, k) in the cheapest periods and discharges in [k, n) in the most
    expensive. Returns the margin (€/MW) and the profile in MW per period: positive = charging (extra
    demand), negative = discharging (extra supply). If no cycle makes money, margin 0 and a null profile.
    """
    e_sold = bat.duration_hours
    e_bought = e_sold / bat.round_trip_efficiency
    best, profile = 0.0, np.zeros_like(p)
    for k in range(1, len(p)):
        if h[:k].sum() < e_bought - 1e-9:
            continue
        if h[k:].sum() < e_sold - 1e-9:
            break  # every later k leaves even fewer periods to discharge
        bought = _allocation(p[:k], h[:k], e_bought, expensive=False)
        sold = _allocation(p[k:], h[k:], e_sold, expensive=True)
        margin = float((p[k:] * sold).sum() - (p[:k] * bought).sum())
        if margin > best:
            best, profile = margin, np.concatenate([bought, -sold]) / h
    return best, profile


def dispatch(curves: pd.DataFrame, power_mw: float, bat: Battery, step_mw: float) -> pd.DataFrame:
    """Splits a fleet of `power_mw` into tranches and returns its effect on the grid.

    Returns timestamp_utc, resolution_min, delta_mw (positive = charging, negative = discharging, as
    curves.prices expects) and price_eur_mwh with the fleet. Also, `attrs["active_mw"]` holds the MW that
    ended up cycling on each day.
    """
    if step_mw <= 0:
        raise ValueError("step_mw must be positive")
    periods = curves[["timestamp_utc", "resolution_min"]].drop_duplicates().sort_values("timestamp_utc")
    ts = pd.DatetimeIndex(periods["timestamp_utc"])
    h = periods["resolution_min"].to_numpy(float) / 60.0
    day = ts.tz_convert(TZ).date
    delta = np.zeros(len(ts))
    active = dict.fromkeys(np.unique(day), 0.0)

    remaining = float(power_mw)
    while remaining > 1e-9:
        q = min(step_mw, remaining)
        remaining -= q
        p = prices(curves, pd.Series(delta, index=ts))["price_eur_mwh"].to_numpy(float)
        for d in active:
            m = day == d
            margin, profile = cycle(p[m], h[m], bat)
            if margin > 0:
                delta[m] += q * profile
                active[d] += q

    out = periods.reset_index(drop=True).assign(delta_mw=delta)
    out["price_eur_mwh"] = prices(curves, pd.Series(delta, index=ts))["price_eur_mwh"].to_numpy(float)
    out.attrs["active_mw"] = active
    return out
