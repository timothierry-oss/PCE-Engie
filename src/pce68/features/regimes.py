"""Regimes of the Spanish day-ahead market.

Five years of prices are not a single market. Training on the whole series mixes situations that no longer
exist, so each period is labelled with the regime it belongs to and models filter on that label.

The boundaries are policy or market dates, they do not come from the data:

    pre_crisis         up to 30/06/2021. TTF gas within its historical range.
    gas_crisis         01/07/2021 - 14/06/2022. TTF soars in summer 2021 (minimum storage, China buying
                       LNG, Russia without spot offers) and the invasion of Ukraine (24/02/2022) makes it
                       worse. Combined cycles set the price almost every hour.
    iberian_exception  15/06/2022 - 31/12/2023. Gas price cap for plants clearing in the day-ahead market
                       (RDL 10/2022). OMIE's price does not include the gas compensation, paid separately:
                       the series is artificially low compared with the real cost.
    normalisation      from 01/01/2024. Gas back to 30-40 €/MWh and solar growing faster than demand: hours
                       at zero or negative prices (115 in 2023, 819 in 2024) and duck curve. It is the
                       market being projected.

One-off events such as the blackout of 28/04/2025 are not a regime: they change operations (more combined
cycles under technical constraints) but barely the day-ahead price.
"""

from __future__ import annotations

import pandas as pd

TZ = "Europe/Madrid"

# (name, first local day included). Each regime lasts until the next one starts.
REGIMES: list[tuple[str, str]] = [
    ("pre_crisis", "1900-01-01"),
    ("gas_crisis", "2021-07-01"),
    ("iberian_exception", "2022-06-15"),
    ("normalisation", "2024-01-01"),
]


def annotate(prices: pd.DataFrame) -> pd.DataFrame:
    """Returns a copy of `prices` with the `regime` column."""
    out = prices.copy()
    local = out["timestamp_utc"].dt.tz_convert(TZ)
    day = local.dt.tz_localize(None).dt.normalize()
    cuts = [pd.Timestamp(d) for _, d in REGIMES[1:]]
    names = [n for n, _ in REGIMES]
    idx = pd.Series(0, index=out.index)
    for cut in cuts:
        idx += (day >= cut).astype(int)
    out["regime"] = pd.Categorical.from_codes(idx.to_numpy(), categories=names, ordered=True)
    return out


def summary(prices: pd.DataFrame) -> pd.DataFrame:
    """One row per regime present in the data, in chronological order.

    Columns: regime, periods, first_day, last_day (local days), mean_price, max_price.
    The mean price is weighted by the duration of each period, so that hours and quarter-hours count the
    same per unit of time.
    """
    if "regime" not in prices:
        prices = annotate(prices)
    df = prices.assign(
        _day=prices["timestamp_utc"].dt.tz_convert(TZ).dt.date,
        _weight=prices["resolution_min"] / 60.0,
    )
    df["_pxh"] = df["price_es"] * df["_weight"]
    g = df.groupby("regime", observed=True)
    out = pd.DataFrame(
        {
            "periods": g.size(),
            "first_day": g["_day"].min(),
            "last_day": g["_day"].max(),
            "mean_price": g["_pxh"].sum() / g["_weight"].sum(),
            "max_price": g["price_es"].max(),
        }
    )
    return out.reset_index().assign(regime=lambda d: d["regime"].astype(str))
