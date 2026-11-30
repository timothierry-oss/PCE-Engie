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
    if "embedded_gw" not in df:  # runs made before phase 5.1
        df["embedded_gw"], df["status"] = 0.0, "computed"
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
    if truth["holds"].nunique() < 2:
        return "no single factor"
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


PAIR_FACTORS = ("embedded_storage", "damping", "horizon")   # a 2 h / 4 h pair shares these


def _row(claim: str, name: str, factors: dict, value: float, holds: bool | None, detail: str = "") -> dict:
    """One line of the per-variant table: holds is None when the claim cannot be evaluated there."""
    return {"claim": claim, "variant": name, **factors, "evaluable": holds is not None,
            "holds": bool(holds) if holds is not None else False, "value": value, "detail": detail}


def _factors(g: pd.DataFrame, keys=FACTORS) -> dict:
    return {f: g[f].iloc[0] for f in keys}


def claim_drop(w: pd.DataFrame, from_gw: float, to_gw: float, pct: float, claim: str) -> list[dict]:
    """Revenue per MW at `to_gw` at least `pct` % below `from_gw` (window means `w`); value = drop in %."""
    rows = []
    for name, g in w.groupby("name", sort=False):
        r = g.set_index("gw")[REVENUE]
        a, b = r.get(float(from_gw), np.nan), r.get(float(to_gw), np.nan)
        ok = np.isfinite(a) and np.isfinite(b) and a > 0
        drop = 100 * (1 - b / a) if ok else np.nan
        detail = "" if ok else f"not computed at {from_gw:g} or {to_gw:g} GW in every year of the window"
        rows.append(_row(claim, name, _factors(g), drop, drop >= pct if ok else None, detail))
    return rows


def claim_drop_smallest(w: pd.DataFrame, to_gw: float, pct: float, claim: str) -> list[dict]:
    """Like `claim_drop`, from the smallest fleet computed in every year of the window (detail = that GW)."""
    rows = []
    for name, g in w.groupby("name", sort=False):
        r = g.set_index("gw")[REVENUE].dropna().sort_index()
        if r.empty or float(to_gw) not in r.index or r.index[0] >= float(to_gw) or r.iloc[0] <= 0:
            rows.append(_row(claim, name, _factors(g), np.nan, None, "no smaller fleet computed"))
            continue
        drop = 100 * (1 - r[float(to_gw)] / r.iloc[0])
        rows.append(_row(claim, name, _factors(g), drop, drop >= pct, f"from {r.index[0]:g} GW"))
    return rows


def claim_duration(w: pd.DataFrame, small_gw, large_gw: float, claim: str) -> list[dict]:
    """4 h earns more per MW than 2 h at every `small_gw` and less at `large_gw`; value = crossover GW.

    One row per pair of variants that differ only by the duration (named after the shared factors).
    """
    rows = []
    for key, g in w.groupby(list(PAIR_FACTORS), sort=False):
        r = g.pivot_table(index="gw", columns="duration_h", values=REVENUE, dropna=False)
        name = f"b-{key[0]}_a{float(key[1]):g}_{key[2]}"
        factors = dict(zip(PAIR_FACTORS, key, strict=True))
        if not {2.0, 4.0} <= set(r.columns):
            rows.append(_row(claim, name, factors, np.nan, None, "2 h or 4 h variant missing"))
            continue
        diff = (r[4.0] - r[2.0]).reindex(sorted(r.index))
        needed = [float(x) for x in small_gw] + [float(large_gw)]
        cross = crossover_gw(diff.index, diff.to_numpy())
        if not all(x in diff.index and np.isfinite(diff[x]) for x in needed):
            rows.append(_row(claim, name, factors, cross, None,
                             "not computed at every GW needed (fleet already in the forecast)"))
            continue
        holds = all(diff[float(x)] > 0 for x in small_gw) and diff[float(large_gw)] < 0
        rows.append(_row(claim, name, factors, cross, holds, "value = crossover GW (4 h - 2 h turns < 0)"))
    return rows


def claim_marginal(df: pd.DataFrame, year: int, claim: str) -> list[dict]:
    """The fleet's marginal revenue turns negative within the grid in `year`; value = N GW (crossing).

    With batteries already in the forecast, the marginal revenue starts at B(t) where a MW earns the
    price-taker revenue (pce68.economics.marginal_revenue)."""
    rows = []
    for name, g in df[df["year"] == int(year)].groupby("name", sort=False):
        base_gw = float(g["embedded_gw"].iloc[0]) if "embedded_gw" in g else 0.0
        base_rev = float(g["revenue_price_taker_keur_mw_year"].iloc[0]) if base_gw > 0 else 0.0
        ok = g[np.isfinite(g[REVENUE]) & (g["gw"] > base_gw + 1e-9)]
        if len(ok) < 2:
            rows.append(_row(claim, name, _factors(g), np.nan, None, "fewer than 2 fleets computed"))
            continue
        n = marginal_negative_gw(ok["gw"], ok[REVENUE], base_gw, base_rev)
        rows.append(_row(claim, name, _factors(g), n, bool(np.isfinite(n)),
                         "value = N GW" + (f", from B = {base_gw:.2f} GW" if base_gw > 0 else "")))
    return rows


def claim_install(df: pd.DataFrame, years, span: int, gw: float, claim: str) -> list[dict]:
    """A MW installed in years[0] earns more over `span` years than one installed in years[1] (constant GW,
    undiscounted sums); value = difference in k€/MW."""
    first, second = int(years[0]), int(years[1])
    rows = []
    for name, g in df[df["gw"] == float(gw)].groupby("name", sort=False):
        r = g.set_index("year")[REVENUE]
        a = [r.get(y, np.nan) for y in range(first, first + span)]
        b = [r.get(y, np.nan) for y in range(second, second + span)]
        if not (np.isfinite(a).all() and np.isfinite(b).all()):
            rows.append(_row(claim, name, _factors(g), np.nan, None, "a year is missing or not computed"))
            continue
        rows.append(_row(claim, name, _factors(g), float(sum(a) - sum(b)), sum(a) > sum(b)))
    return rows


def evaluate_claims(df: pd.DataFrame, claims: dict, window) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every candidate conclusion (config uncertainty.claims) in every variant.

    Returns (per variant: claim, variant, factors, evaluable, holds, value, detail;
    summary per claim: text, variants, true, evaluable, value_min, value_max, status). Status "robust" only
    if the claim holds in every variant; otherwise "depends on <factor>" (`responsible_factor`).
    """
    c, (w0, w1) = claims, window
    w = window_mean(df, window)
    texts = {}
    rows = []
    k = "1"
    texts[k] = (f"Revenue per MW at {c['drop_to_gw']:g} GW is at least {c['drop_pct']:g}% below its value at "
                f"{c['drop_from_gw']:g} GW (mean {w0}-{w1})")
    rows += claim_drop(w, c["drop_from_gw"], c["drop_to_gw"], c["drop_pct"], k)
    k = "1b"
    texts[k] = (f"Revenue per MW at {c['drop_to_gw']:g} GW is at least {c['drop_pct']:g}% below its value at "
                f"the smallest fleet computed in every year (mean {w0}-{w1})")
    rows += claim_drop_smallest(w, c["drop_to_gw"], c["drop_pct"], k)
    k = "2"
    small = ", ".join(f"{x:g}" for x in c["duration_small_gw"])
    texts[k] = (f"The 4 h battery earns more per MW than the 2 h at {small} GW and less at "
                f"{c['duration_large_gw']:g} GW (mean {w0}-{w1}); value = crossover GW")
    rows += claim_duration(w, c["duration_small_gw"], c["duration_large_gw"], k)
    k = "3"
    texts[k] = (f"The fleet's marginal revenue turns negative within the grid in {c['marginal_year']}; "
                "value = GW beyond which it is negative")
    rows += claim_marginal(df, c["marginal_year"], k)
    y1, y2 = c["install_years"]
    e1, e2 = y1 + c["install_span"] - 1, y2 + c["install_span"] - 1
    for gw in c["install_gw"]:
        k = f"4 ({gw:g} GW)"
        texts[k] = (f"A MW installed in {y1} earns more over {y1}-{e1} than one installed in {y2} over "
                    f"{y2}-{e2}, at a constant {gw:g} GW (undiscounted); value = difference in k€/MW")
        rows += claim_install(df, c["install_years"], c["install_span"], gw, k)
    per = pd.DataFrame(rows)
    summary = []
    for k in texts:
        g = per[per["claim"] == k] if len(per) else per
        vals = g.loc[g["evaluable"], "value"].dropna() if len(g) else pd.Series(dtype=float)
        summary.append({"claim": k, "text": texts[k], "variants": len(g), "true": int(g["holds"].sum()),
                        "evaluable": int(g["evaluable"].sum()) if len(g) else 0,
                        "value_min": vals.min() if len(vals) else np.nan,
                        "value_max": vals.max() if len(vals) else np.nan, "status": claim_status(g)})
    return per, pd.DataFrame(summary)


def claim_status(g: pd.DataFrame) -> str:
    """robust (true and evaluable in every variant), not evaluable, false where evaluable, or depends on.

    Only 24/24 is robust. When the claim is true wherever it can be evaluated but some variants cannot
    evaluate it (typically a fleet that is already in the forecast with B estimated), it still "depends on"
    the factor that makes it unevaluable, and the status says so: that factor does not make it false.
    """
    n = len(g)
    n_eval = int(g["evaluable"].sum()) if n else 0
    n_true = int(g["holds"].sum()) if n else 0
    if n_eval == 0:
        return "not evaluable"
    if n_true == n:
        return "robust"
    if n_true == 0:
        missing = f" (not evaluable in {n - n_eval})" if n_eval < n else ""
        return "false in every evaluable variant" + missing
    if n_true == n_eval:
        return (f"depends on {responsible_factor(g)}: true in every evaluable variant, "
                f"not evaluable in {n - n_eval}")
    return f"depends on {responsible_factor(g)}"
