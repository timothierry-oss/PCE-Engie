"""Battery deployment scenarios: installed GW in Spain, month by month.

A scenario is either a constant power (the GW grid of config forecast.gw) or a trajectory: installed GW for
some years (config forecast.trajectories), interpolated month by month.

Conventions (open to review):

* The value of a year is the power installed on 31 December of that year (as the PNIEC targets are
  expressed). Month M of year Y gets the linear interpolation at the middle of the month, between the
  year-end points around it.
* No extrapolation: every month must lie between the first and the last year-end given. To simulate 2027,
  the value at the end of 2026 is therefore needed. Years left at null are skipped (interpolated over).
* The price response was learned for a net fleet power within [-17, +17] GW (config response.levels_gw):
  a scenario above the largest level is refused, because the response would be extrapolated flat and the
  effect of the extra GW silently ignored.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def year_end_points(values: dict) -> tuple[np.ndarray, np.ndarray]:
    """{year: GW or None} -> (time of each 31/12 in fractional years, GW), without the null years."""
    pts = sorted((int(y), float(v)) for y, v in (values or {}).items() if v is not None)
    if len(pts) < 2:
        raise ValueError("a trajectory needs at least two years with a value (the others may be null)")
    years = np.array([y for y, _ in pts], float)
    gw = np.array([v for _, v in pts], float)
    if (gw < 0).any():
        raise ValueError("installed power cannot be negative")
    return years + 1.0, gw  # 31/12 of year Y = start of year Y + 1


def month_time(months) -> np.ndarray:
    """'YYYY-MM' -> middle of the month in fractional years (2027-01 -> 2027 + 0.5/12)."""
    p = pd.PeriodIndex(list(months), freq="M")
    return p.year.to_numpy(float) + (p.month.to_numpy(float) - 0.5) / 12


def trajectory_by_month(values: dict, months, max_gw: float | None = None) -> np.ndarray:
    """GW installed in each month 'YYYY-MM' of `months` for a trajectory {year: GW or None}."""
    x, gw = year_end_points(values)
    t = month_time(months)
    outside = (t < x[0]) | (t > x[-1])
    if outside.any():
        bad = [m for m, o in zip(months, outside, strict=True) if o]
        span = f"{int(x[0]) - 1}-{int(x[-1]) - 1}, values at 31/12"
        more = " ..." if len(bad) > 3 else ""
        raise ValueError(f"months outside the trajectory ({span}): {bad[:3]}{more}. "
                         "Give the year before the first month.")
    out = np.interp(t, x, gw)
    check_max(out, max_gw)
    return out


def constant_by_month(gw: float, months, max_gw: float | None = None) -> np.ndarray:
    """The same installed power in every month."""
    out = np.full(len(list(months)), float(gw))
    check_max(out, max_gw)
    return out


def check_max(gw: np.ndarray, max_gw: float | None) -> None:
    if max_gw is not None and np.max(gw, initial=0.0) > max_gw + 1e-9:
        raise ValueError(f"{np.max(gw):g} GW exceeds the largest power the price response was learned for "
                         f"({max_gw:g} GW): extend response.levels_gw and rerun scripts/13 first")
