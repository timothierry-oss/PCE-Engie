"""Uncertainty grid of phase 5: variants of the reference chain and what stays true in all of them.

ENGIE has not yet said whether its forecast already holds batteries, which trajectory to use, nor the costs.
Each unknown becomes a parameter and each parameter a range (config uncertainty.factors):

    embedded_storage   none | estimated       batteries already in the forecast, B(t) (pce68.model.forecast)
    damping            1 | 0.75 | 0.5         alpha of the price response (flexibility the curves keep fixed)
    duration_h         2 | 4                  battery duration
    horizon            month | day            LP foresight: perfect over the month, or day by day

that is 24 variants of scripts/14_lp_forecast.py on the constant GW grid, each in its own folder named after
its factors (`variant_name`, e.g. b-estimated_a0.75_4h_day). scripts/run_uncertainty.py runs them and marks
each finished run with a done.json file (`is_done`); scripts/16_uncertainty.py reads them back (`load_runs`)
and summarises them with the functions below.

Definitions used by the summary (ASSUMPTIONS of presentation, thresholds in config uncertainty.claims):

* Revenue per MW = revenue_equilibrium_keur_mw_year of script 14: revenue of the fleet ADDED to the forecast
  per MW added. With B(t) > 0, a fleet of X GW installed in total with X <= B(t) is not computed (NaN).
* Window mean (`window_mean`): mean over the years of the window (2027-2030 by default); NaN if any year of
  the window is missing or not computed, so that a mean never mixes different sets of years.
* Central case: config uncertainty.central (none, alpha = 1, month), for each duration.
* A candidate conclusion is ROBUST only if it can be evaluated and is true in every variant. Otherwise it
  "depends on" the factor whose levels separate the variants where it holds from the others
  (`responsible_factor`); a variant where it cannot be evaluated (e.g. 1 GW <= B(t)) counts as not true.
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pce68.economics import marginal_revenue

FACTORS = ("embedded_storage", "damping", "duration_h", "horizon")
DONE = "done.json"
REVENUE = "revenue_equilibrium_keur_mw_year"


def variant_name(embedded_storage: str, damping: float, duration_h: float, horizon: str) -> str:
    """Readable folder name of a variant: b-<storage>_a<alpha>_<duration>h_<horizon>."""
    return f"b-{embedded_storage}_a{float(damping):g}_{float(duration_h):g}h_{horizon}"


def variants(factors: dict) -> list[dict]:
    """Every combination of the factors (config uncertainty.factors), with its name, in a stable order."""
    missing = set(FACTORS) - set(factors)
    if missing:
        raise ValueError(f"config uncertainty.factors lacks {sorted(missing)}")
    out = []
    for b, a, d, h in itertools.product(*(factors[f] for f in FACTORS)):
        v = {"embedded_storage": str(b), "damping": float(a), "duration_h": float(d), "horizon": str(h)}
        out.append({"name": variant_name(**v), **v})
    return out


def runs_folder(runs: Path, years: list[int] | None) -> Path:
    """Folder of the runs: `runs` for the full forecast, `runs`_y<years> for a test on some years."""
    if not years:
        return runs
    return runs.with_name(runs.name + "_y" + "-".join(str(y) for y in sorted(years)))


def is_done(folder: Path, years: list[int] | None = None) -> bool:
    """True if the variant in `folder` finished (done.json) for the same years (None = all of them)."""
    path = folder / DONE
    if not path.exists() or not (folder / "annual_summary.csv").exists():
        return False
    done = json.loads(path.read_text(encoding="utf-8"))
    return sorted(done.get("years") or []) == sorted(years or [])


def command(script: Path, variant: dict, out: Path, years: list[int] | None = None) -> list[str]:
    """Arguments of scripts/14_lp_forecast.py for a variant (after the Python executable)."""
    args = [str(script), "--embedded-storage", variant["embedded_storage"], "--damping",
            f"{variant['damping']:g}", "--duration", f"{variant['duration_h']:g}", "--horizon",
            variant["horizon"], "--out", str(out)]
    if years:
        args += ["--years", *map(str, years)]
    return args


def load_runs(folder: Path) -> pd.DataFrame:
    """annual_summary.csv of every finished variant in `folder`, plus the factors and gw (float)."""
    parts = []
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()) if folder.exists() else []:
        if not (sub / DONE).exists():
            continue
        done = json.loads((sub / DONE).read_text(encoding="utf-8"))
        df = pd.read_csv(sub / "annual_summary.csv")
        for f in FACTORS:
            df[f] = done["factors"][f]
        df["name"] = sub.name
        parts.append(df)
    if not parts:
        raise FileNotFoundError(f"no finished variant in {folder}: run scripts/run_uncertainty.py first")
    df = pd.concat(parts, ignore_index=True)
    df["gw"] = df["fleet"].astype(float)
    df["damping"] = df["damping"].astype(float)
    df["duration_h"] = df["duration_h"].astype(float)
    return df


def is_central(df: pd.DataFrame, central: dict) -> pd.Series:
    """Rows of the central case (any duration)."""
    m = pd.Series(True, index=df.index)
    for f, v in central.items():
        m &= (df[f].astype(float) == float(v)) if f == "damping" else (df[f] == v)
    return m


def window_mean(df: pd.DataFrame, years, column: str = REVENUE) -> pd.DataFrame:
    """Mean of `column` over the years `years[0]..years[1]` per (variant, gw); NaN if any year is missing."""
    first, last = int(years[0]), int(years[1])
    n = last - first + 1
    w = df[(df["year"] >= first) & (df["year"] <= last)]
    keys = ["name", *FACTORS, "gw"]
    g = w.groupby(keys, sort=False)[column]
    out = g.mean().rename(column).reset_index()
    complete = (g.count() == n).to_numpy()
    out.loc[~complete, column] = np.nan
    return out


def tornado(df: pd.DataFrame, central: dict, gw: float, year: int, duration_h: float,
            factors: dict, column: str = REVENUE) -> tuple[float, pd.DataFrame]:
    """Revenue at (gw, year, duration) when each factor moves alone, the others at the central case.

    Returns (central value, table with factor, level, value, low, high, width), sorted by width (largest
    first). low/high span the central value and every level of the factor.
    """
    sel = df[(df["gw"] == float(gw)) & (df["year"] == int(year)) & (df["duration_h"] == float(duration_h))]
    base = sel[is_central(sel, central)][column]
    if len(base) != 1:
        raise ValueError(f"central case missing (or repeated) at {gw:g} GW, {year}, {duration_h:g} h")
    centre = float(base.iloc[0])
    rows = []
    for f, levels in factors.items():
        if f not in central:
            continue
        values = {}
        for level in levels:
            case = {**central, f: level}
            v = sel[is_central(sel, case)][column]
            values[level] = float(v.iloc[0]) if len(v) == 1 else np.nan
        finite = [v for v in values.values() if np.isfinite(v)] + [centre]
        rows.append({"factor": f, "levels": values, "low": min(finite), "high": max(finite),
                     "width": max(finite) - min(finite),
                     "not_computed": [k for k, v in values.items() if not np.isfinite(v)]})
    table = pd.DataFrame(rows).sort_values("width", ascending=False, ignore_index=True)
    return centre, table


def crossover_gw(gw, difference) -> float:
    """First GW where `difference` (sorted by gw) turns from positive to negative (linear interpolation).

    NaN if it never turns negative within the grid, or if it is negative from the first point."""
    x = np.asarray(gw, float)
    y = np.asarray(difference, float)
    order = np.argsort(x)
    x, y = x[order], y[order]
    ok = np.isfinite(y)
    x, y = x[ok], y[ok]
    if len(x) == 0 or y[0] <= 0:
        return float("nan")
    below = np.flatnonzero(y < 0)
    if len(below) == 0:
        return float("nan")
    i = int(below[0])
    return float(x[i - 1] + y[i - 1] * (x[i] - x[i - 1]) / (y[i - 1] - y[i]))


def marginal_negative_gw(gw, revenue, base_gw: float = 0.0, base_revenue: float = 0.0) -> float:
    """GW beyond which the fleet's marginal revenue is negative (crossing of the segment midpoints).

    `gw`, `revenue`: average revenue per MW at each computed fleet size (NaN rows are dropped). With batteries
    already in the forecast, the first segment starts at `base_gw` (B) where every MW earns `base_revenue`.
    NaN if the marginal revenue stays positive over the whole grid; the first midpoint if it is negative
    from the start.
    """
    x = np.asarray(gw, float)
    r = np.asarray(revenue, float)
    ok = np.isfinite(r)
    if ok.sum() == 0:
        return float("nan")
    m = marginal_revenue(x[ok], r[ok], base_gw, base_revenue)
    mid, mr = m["gw_mid"].to_numpy(), m["marginal_revenue"].to_numpy()
    if mr[0] < 0:
        return float(mid[0])
    return crossover_gw(mid, mr)


def responsible_factor(truth: pd.DataFrame, factors=FACTORS) -> str:
    """The factor that best separates the variants where a claim holds (column `holds`, bool) from the others.

    A factor separates perfectly when, for each of its levels, the claim holds in all or in none of the
    variants: it is then returned alone. Otherwise the factor whose levels differ most in the share of
    variants where the claim holds, with "mainly".
    """
    best, best_gap = None, -1.0
    for f in factors:
        if f not in truth or truth[f].nunique() < 2:
            continue
        share = truth.groupby(f)["holds"].mean()
        if set(share.round(9)) <= {0.0, 1.0}:
            return f
        gap = float(share.max() - share.min())
        if gap > best_gap:
            best, best_gap = f, gap
    return f"mainly {best}" if best else "no single factor"
