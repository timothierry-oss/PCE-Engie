"""Arbitrage of a battery on the day-ahead market, as a price taker.

Assumptions (all open to review, gathered here rather than spread through the code):

* 1 MW of power; revenue is in €/MW and scales linearly.
* Price taker: the battery does not move the price. Reasonable with 0.1 GW installed today; not with the
  17 GW of the PNIEC for 2030, where the revenue of this simulation is a ceiling.
* Perfect foresight of the day's prices (known after clearing, at 13:00 on D-1). Another ceiling: in
  reality bids are placed without knowing them.
* At most one full cycle per day, charging before discharging. With 2 h of duration and the Spanish duck
  curve (solar trough, evening peak) almost all the value is in that cycle.
* Round-trip efficiency applied on charging: discharging E MWh requires buying E/efficiency MWh, always at
  1 MW at most.
* Yearly cycle cap: if the year has more profitable days than allowed cycles, the best days are kept.
* Day-ahead energy only. No balancing services, no degradation, no grid fees or operating costs.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

TZ = "Europe/Madrid"


@dataclass(frozen=True)
class Battery:
    duration_hours: float
    round_trip_efficiency: float
    max_cycles_per_year: int

    def __post_init__(self) -> None:
        if not 0 < self.round_trip_efficiency <= 1:
            raise ValueError("round_trip_efficiency must be in (0, 1]")
        if self.duration_hours <= 0:
            raise ValueError("duration_hours must be positive")


def _extreme_cost(p: np.ndarray, h: np.ndarray, energy: float, expensive: bool) -> float:
    """€ of moving `energy` MWh at 1 MW in the most expensive (or cheapest) periods. NaN if it cannot."""
    if h.sum() < energy - 1e-9:
        return np.nan
    order = np.argsort(-p if expensive else p, kind="stable")
    p, h = p[order], h[order]
    taken = np.clip(energy - (np.cumsum(h) - h), 0, h)
    return float((p * taken).sum())


def optimal_cycle(p: np.ndarray, h: np.ndarray, bat: Battery) -> float:
    """Best margin (€/MW) of one cycle in a day: charge in [0, k), discharge in [k, n).

    For each cut k, energy is bought in the cheapest periods before k and sold in the most expensive ones from
    k on. It is exact for one cycle with charging and discharging at rated power. Returns 0 if no cycle makes
    money.
    """
    e_sold = bat.duration_hours
    e_bought = e_sold / bat.round_trip_efficiency
    best = 0.0
    for k in range(1, len(p)):
        bought = _extreme_cost(p[:k], h[:k], e_bought, expensive=False)
        if np.isnan(bought):
            continue
        sold = _extreme_cost(p[k:], h[k:], e_sold, expensive=True)
        if np.isnan(sold):
            break  # every later k leaves even fewer periods to discharge
        best = max(best, sold - bought)
    return best


def simulate_price_taker(prices: pd.DataFrame, bat: Battery) -> pd.DataFrame:
    """Daily arbitrage revenue of 1 MW of battery.

    `prices` needs timestamp_utc, price_es (€/MWh) and resolution_min.
    Returns one row per local day: day, revenue_eur_per_mw, cycles (0 or 1).
    """
    day = prices["timestamp_utc"].dt.tz_convert(TZ).dt.date
    rows = []
    for d, g in prices.groupby(day, sort=True):
        g = g.sort_values("timestamp_utc")
        margin = optimal_cycle(g["price_es"].to_numpy(float), g["resolution_min"].to_numpy(float) / 60.0, bat)
        rows.append((d, margin))
    out = pd.DataFrame(rows, columns=["day", "revenue_eur_per_mw"])
    out["cycles"] = (out["revenue_eur_per_mw"] > 0).astype(int)

    # Yearly cap: outside the best days, the battery does not cycle.
    year = pd.to_datetime(out["day"]).dt.year
    rank = out.groupby(year)["revenue_eur_per_mw"].rank(method="first", ascending=False)
    beyond = rank > bat.max_cycles_per_year
    out.loc[beyond, ["revenue_eur_per_mw", "cycles"]] = 0
    return out
