"""Units and labels shared by every summary output.

* Revenue per MW is computed per day (€/MW/day) and also given per year in k€/MW/year:
  k€/MW/year = €/MW/day × DAYS_PER_YEAR / 1000. DAYS_PER_YEAR = 365 is a convention (a leap year has one
  more day; the difference, 0.3 %, is far below the model uncertainty).
* GW labels in column names: 5.0 -> "5", 7.5 -> "7.5", so that `lp_5GW` keeps its old name and decimal
  powers stay readable (`lp_7.5GW`).
"""

from __future__ import annotations

import numpy as np

DAYS_PER_YEAR = 365


def eur_mw_day_to_keur_mw_year(value):
    """€/MW/day -> k€/MW/year (number, array or pandas object)."""
    return value * DAYS_PER_YEAR / 1000


def gw_label(gw: float) -> str:
    """Label of a power in GW for column and file names: 5.0 -> '5', 7.5 -> '7.5', 12.25 -> '12.25'."""
    g = float(gw)
    if not np.isfinite(g):
        raise ValueError(f"invalid power: {gw!r}")
    return f"{g:g}"
