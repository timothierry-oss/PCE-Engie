"""Daily metrics on the price series, and fleet metrics grouped by month or season."""

from __future__ import annotations

import numpy as np
import pandas as pd

TZ = "Europe/Madrid"


def _days(prices: pd.DataFrame):
    """Iterates (local_day, prices of the day, hours of each period)."""
    day = prices["timestamp_utc"].dt.tz_convert(TZ).dt.date
    for d, g in prices.groupby(day, sort=True):
        g = g.sort_values("timestamp_utc")
        yield d, g["price_es"].to_numpy(float), (g["resolution_min"].to_numpy(float) / 60.0)


def _extreme_mean(p: np.ndarray, h: np.ndarray, hours: float, expensive: bool) -> float:
    """Time-weighted mean price of the `hours` most expensive (or cheapest) hours of the day."""
    order = np.argsort(-p if expensive else p, kind="stable")
    p, h = p[order], h[order]
    cum = np.cumsum(h)
    taken = np.clip(hours - (cum - h), 0, h)  # how much of each period enters the window
    return float((p * taken).sum() / hours)


def daily_spread(prices: pd.DataFrame, hours: float) -> pd.DataFrame:
    """Capturable spread of each day: mean of the `hours` most expensive minus mean of the cheapest.

    It is the reference metric for arbitrage with a battery of `hours` duration: gross, without efficiency
    or time order (charging before discharging). The realistic revenue comes from `pce68.dispatch.battery`.

    Returns columns `local_day` and `spread_<hours>h` (e.g. `spread_2h`).
    Days with less than 2·`hours` of data are NaN.
    """
    col = f"spread_{hours:g}h"
    rows = []
    for d, p, h in _days(prices):
        if h.sum() < 2 * hours:
            s = np.nan
        else:
            s = _extreme_mean(p, h, hours, expensive=True) - _extreme_mean(p, h, hours, expensive=False)
        rows.append((d, s))
    return pd.DataFrame(rows, columns=["local_day", col])


SEASONS = {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM", 6: "JJA", 7: "JJA", 8: "JJA",
           9: "SON", 10: "SON", 11: "SON"}  # meteorological seasons: winter, spring, summer, autumn


def season(month_number) -> np.ndarray:
    """Meteorological season of each month number (1-12): DJF, MAM, JJA or SON."""
    return np.array([SEASONS[int(m)] for m in np.atleast_1d(month_number)])


def fleet_metrics_by(df: pd.DataFrame, by: list[str], hours: float) -> pd.DataFrame:
    """Prices, spreads and fleet revenue per group (e.g. month or season) of a simulated fleet.

    `df`: one row per period with timestamp_utc, resolution_min, base_price, fleet_price, fleet_mw (net power,
    positive = charging) and installed_mw (MW installed at that period), plus the `by` columns. Revenue per
    MW = fleet revenue / (installed MW x days), so it also works when the installed power changes.
    Returns per group: days, mean_price_base, mean_price_fleet, spread_<hours>h_base / _fleet (mean daily
    spread) and revenue_eur_mw_day.
    """
    rows = []
    for key, g in df.groupby(by, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        h = g["resolution_min"].to_numpy(float) / 60
        day = g["timestamp_utc"].dt.tz_convert(TZ).dt.date
        days = day.nunique()
        installed = g.groupby(day)["installed_mw"].mean().sum()  # MW x days
        revenue = float(-(g["fleet_mw"] * g["fleet_price"] * h).sum())
        row = dict(zip(by, key, strict=True))
        row["days"] = days
        row["mean_price_base"] = float(g["base_price"].mean())
        row["mean_price_fleet"] = float(g["fleet_price"].mean())
        for col, name in (("base_price", "base"), ("fleet_price", "fleet")):
            sp = daily_spread(g.rename(columns={col: "price_es"}), hours)
            row[f"spread_{hours:g}h_{name}"] = float(sp.iloc[:, 1].mean())
        row["revenue_eur_mw_day"] = revenue / installed if installed > 0 else np.nan
        rows.append(row)
    return pd.DataFrame(rows)
