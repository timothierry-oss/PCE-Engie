"""Summary of the uncertainty grid (phase 5): what each unknown changes, and what stays true in every case.

    uv run python scripts/16_uncertainty.py                       # the full grid (config uncertainty.runs)
    uv run python scripts/16_uncertainty.py --runs data/processed/forecast_lp/uncertainty_y2027 \
        --window 2027 2027                                 # the 2027 test of scripts/run_uncertainty.py
    uv run python scripts/16_uncertainty.py --trajectory illustrative_test   # draw a trajectory on the map

Reads every finished variant of scripts/run_uncertainty.py (annual_summary.csv + done.json), route A of
scripts/12_adjust_forecast.py (forecast_adjusted/<case>/) and the precision run of script 14 when it exists
(config uncertainty.precision). Definitions (window mean, central case, robust, depends on): header of
pce68.uncertainty. The thresholds of the candidate conclusions (config uncertainty.claims) are CHOICES OF
WORDING, not results.

CONFIDENTIAL: outputs in data/processed/uncertainty/ (uncertainty_y<years> for a test), ignored by git.
Figures and tables in English; summary.md in French, for the team:

    tornado.png / tornado.csv     revenue per MW at the reference points when each factor moves alone, the
                                  others at the central case, bars sorted by size
    fan.png / fan.csv             revenue per MW (window mean) against the GW installed: central case and
                                  min-max over the variants, one curve per duration
    heatmap.png                   year x GW map of the revenue per MW (central case, 2 h and 4 h) with
                                  iso-revenue lines; trajectories drawn when they are given
    model_uncertainty.png / .csv  route A (emulator, script 12) against route B (script 14), central case:
                                  spread and revenue per year, and the coverage of the training domain
    claims_by_variant.csv         each candidate conclusion in each variant
    robust_conclusions.csv        per conclusion: in how many variants it holds, range, robust / depends on
    precision.csv                 revenue with LP tranches twice finer (only if the precision run exists)
    all_variants.csv              the annual summaries of every variant, in one table
    summary.md                    half a page in French: key figures, what is robust, what depends on what

Years whose coverage (all_in_range_excl_ccgt_pct of script 14) falls below uncertainty.coverage_threshold_pct
are hatched "extrapolation" on the figures with a year axis, and flagged in the notes of the others.

Route A revenue (an ASSUMPTION of this script): route A has no battery schedule, so its revenue is that of
1 MW taking the emulator's price (gbm_delta at X GW) as given, with one LP per month: the same battery and
foresight as the price taker of route B.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator

from pce68.dispatch.battery import Battery
from pce68.dispatch.lp import plan_lp
from pce68.model.forecast import TZ, select_case
from pce68.scenarios import trajectory_by_month
from pce68.uncertainty import (
    FACTORS,
    REVENUE,
    evaluate_claims,
    is_central,
    load_runs,
    tornado,
    variants,
    window_mean,
)
from pce68.units import eur_mw_day_to_keur_mw_year

ROOT = Path(__file__).resolve().parents[1]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
BLUE, ORANGE = "#2a78d6", "#eb6834"
DURATION_COLOURS = {2.0: BLUE, 4.0: ORANGE}
RAMP = ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]
SEQUENTIAL = LinearSegmentedColormap.from_list("blues", plt.cm.Blues(np.linspace(0.05, 0.85, 256)))
FACTOR_LABELS = {"embedded_storage": "Batteries already in the forecast", "damping": "Damping α",
                 "horizon": "LP horizon", "duration_h": "Duration"}
FACTOR_FR = {"embedded_storage": "batteries déjà dans la prévision (B)", "damping": "amortissement α",
             "horizon": "horizon du LP", "duration_h": "durée de la batterie"}
LEVEL_FR = {"none": "aucune", "estimated": "estimées", "month": "mois", "day": "jour"}


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def shown(path: Path) -> Path:
    """Path relative to the project when it is inside it."""
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path


def span(window) -> str:
    """'2027-2030', or '2027' for a single year."""
    return f"{window[0]}" if int(window[0]) == int(window[1]) else f"{window[0]}-{window[1]}"


def level_label(factor: str, level) -> str:
    if factor == "damping":
        return f"α {float(level):g}"
    if factor == "embedded_storage":
        return f"B {level}"
    return str(level)


def hatch_years(ax, years, label: bool = False, over: bool = False) -> None:
    """Hatches the extrapolation years (one band per year) on an axis whose x is the year.

    `over`: drawn above the plotted cells (maps), otherwise behind the lines."""
    for y in years:
        ax.axvspan(y - 0.5, y + 0.5, facecolor="none", hatch="///", edgecolor=INK_2 if over else GREY,
                   alpha=0.45 if over else 0.35, linewidth=0, zorder=2 if over else 0)
    if label and len(years):
        ax.text(np.mean(years), 1.0, "extrapolation", transform=ax.get_xaxis_transform(), ha="center",
                va="bottom", fontsize=8, color=INK_2)


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    u, fc = cfg["uncertainty"], cfg["forecast"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", help="folder of the runs (default: config uncertainty.runs)")
    ap.add_argument("--window", type=int, nargs=2, help="years averaged (default: config uncertainty.window)")
    ap.add_argument("--trajectory", nargs="+", default=[],
                    help="trajectories of config forecast.trajectories to draw on the map, even illustrative")
    ap.add_argument("--case", help="forecast case of route A (default: the first one)")
    ap.add_argument("--out", help="output folder (default: config uncertainty.output, _y<years> for a test)")
    args = ap.parse_args()
    runs = ROOT / (args.runs or u["runs"])
    window = tuple(args.window or u["window"])
    central, thr = u["central"], float(u["coverage_threshold_pct"])
    df = load_runs(runs)
    out = ROOT / (args.out or u["output"] + runs.name.removeprefix(Path(u["runs"]).name))  # _y2027: test
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "all_variants.csv", index=False, float_format="%.3f")
    expected = len(variants(u["factors"]))
    names = df["name"].nunique()
    print(f"{names} of {expected} variants found in {shown(runs)}; years "
          f"{df['year'].min()}-{df['year'].max()}; window {window[0]}-{window[1]}")
    if names < expected:
        print(f"WARNING: {expected - names} variants missing: run scripts/run_uncertainty.py first")

    coverage = (df[is_central(df, central)].groupby("year")["all_in_range_excl_ccgt_pct"].first())
    extrapolation = [int(y) for y, c in coverage.items() if c < thr]
    in_window = [y for y in extrapolation if window[0] <= y <= window[1]]

    # 1. tornado
    points = []
    for p in u["tornado"]:
        try:
            centre, table = tornado(df, central, p["gw"], p["year"], u["tornado_duration_h"], u["factors"])
        except ValueError as e:
            print(f"Tornado at {p['gw']} GW in {p['year']}: {e}")
            centre, table = np.nan, None
        points.append({**p, "centre": centre, "table": table, "coverage": coverage.get(p["year"], np.nan)})
    tornado_rows = [{"gw": p["gw"], "year": p["year"], "duration_h": u["tornado_duration_h"],
                     "central": p["centre"], "factor": r["factor"], "low": r["low"], "high": r["high"],
                     "width": r["width"], **{f"value_{level_label(r['factor'], k)}": v
                                             for k, v in r["levels"].items()}}
                    for p in points if p["table"] is not None for _, r in p["table"].iterrows()]
    pd.DataFrame(tornado_rows).to_csv(out / "tornado.csv", index=False, float_format="%.2f")
    tornado_figure(points, central, u["tornado_duration_h"], thr, out / "tornado.png")

    # 2. fan chart
    w = window_mean(df, window)
    fan = fan_table(w, central)
    fan.to_csv(out / "fan.csv", index=False, float_format="%.2f")
    fan_figure(fan, window, in_window, thr, len(variants(u["factors"])) // len(u["factors"]["duration_h"]),
               out / "fan.png")

    # 3. year x GW map
    trajectories = trajectories_by_year(fc.get("trajectories") or {}, args.trajectory,
                                        sorted(df["year"].unique()))
    heatmap_figure(df[is_central(df, central)], extrapolation, trajectories, thr, out / "heatmap.png")

    # 4. model uncertainty: route A against route B
    case = select_case(fc, args.case)
    model = model_table(df[is_central(df, central)], cfg, case, u)
    if model is not None:
        model.to_csv(out / "model_uncertainty.csv", index=False, float_format="%.3f")
        model_figure(model, coverage, extrapolation, thr, out / "model_uncertainty.png")

    # 5. candidate conclusions
    per, claims = evaluate_claims(df, u["claims"], window)
    per.to_csv(out / "claims_by_variant.csv", index=False, float_format="%.3f")
    claims["note"] = "Thresholds are choices of wording (config uncertainty.claims), not results."
    claims.to_csv(out / "robust_conclusions.csv", index=False, float_format="%.2f")

    # 6. precision check (LP tranches twice finer), if the run exists
    precision = precision_table(df[is_central(df, central)], cfg, u)
    if precision is not None:
        precision.to_csv(out / "precision.csv", index=False, float_format="%.3f")

    text = summary_md(df, fan, points, claims, model, precision, coverage, extrapolation, window, u, runs)
    (out / "summary.md").write_text(text, encoding="utf-8")

    pd.set_option("display.width", 220)
    pd.set_option("display.max_colwidth", 70)
    print("\nCandidate conclusions:")
    print(claims[["claim", "variants", "true", "evaluable", "value_min", "value_max", "status"]]
          .round(1).to_string(index=False))
    if precision is not None:
        print("\nPrecision check (tranches twice finer):")
        print(precision.round(2).to_string(index=False))
    print(f"\nSaved to {shown(out)}/ (ignored by git)")


def tornado_figure(points: list[dict], central: dict, duration: float, thr: float, out: Path) -> None:
    fig, axes = plt.subplots(1, len(points), figsize=(6.4 * len(points), 3.9), squeeze=False)
    for ax, p in zip(axes[0], points, strict=True):
        title = f"{p['gw']:g} GW in {p['year']}, {duration:g} h battery"
        if p["table"] is None:
            ax.text(0.5, 0.5, f"{title}: not computed", ha="center", va="center", fontsize=10, color=INK_2,
                    transform=ax.transAxes)
            ax.axis("off")
            continue
        t = p["table"]
        ys = np.arange(len(t))[::-1]
        for y, (_, r) in zip(ys, t.iterrows(), strict=True):
            ax.barh(y, max(r["high"] - r["low"], 1e-9), left=r["low"], height=0.45, color=BLUE)
            for level, v in r["levels"].items():
                if not np.isfinite(v) or str(level) == str(central.get(r["factor"])):
                    continue  # the central level is the vertical line
                ax.annotate(f"{level_label(r['factor'], level)}: {v:.1f}", (v, y + 0.23), xytext=(0, 2),
                            textcoords="offset points", ha="center", va="bottom", fontsize=7, color=INK_2)
            if r["not_computed"]:
                missing = ", ".join(level_label(r["factor"], k) for k in r["not_computed"])
                ax.annotate(f"not computed: {missing}", (r["high"], y), xytext=(6, -3),
                            textcoords="offset points", fontsize=7, color=INK_2)
        ax.axvline(p["centre"], color=INK, linewidth=1.2)
        ax.set_yticks(ys, [FACTOR_LABELS[f] for f in t["factor"]])
        ax.set_ylim(-0.7, len(t) - 0.2)
        ax.set_xlabel("Revenue per MW (k€/MW/year); vertical line = central case", fontsize=9, color=INK_2)
        extrapolated = np.isfinite(p["coverage"]) and p["coverage"] < thr
        note = (f"\nextrapolation year (hatched): coverage {p['coverage']:.0f}% < {thr:g}%"
                if extrapolated else "")
        ax.set_title(f"{title}: central {p['centre']:.1f} k€/MW/year{note}", loc="left", fontsize=10,
                     color=INK)
        lo, hi = t["low"].min(), t["high"].max()
        pad = 0.15 * (hi - lo) if hi > lo else 1.0
        ax.set_xlim(lo - pad, hi + pad)
        style(ax)
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#e6e5e0", linewidth=0.8)
        ax.grid(axis="y", visible=False)
        if extrapolated:
            ax.add_patch(plt.Rectangle((0, 0), 1, 1, transform=ax.transAxes, facecolor="none", hatch="///",
                                       edgecolor=GREY, alpha=0.3, linewidth=0, zorder=0))
    fig.suptitle("What moves the revenue per MW: each factor alone, the others at the central case "
                 "(no batteries in the forecast, α = 1, monthly LP)", x=0.01, ha="left", fontsize=11,
                 color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def fan_table(w: pd.DataFrame, central: dict) -> pd.DataFrame:
    """Per duration and GW: central window mean, min and max over the variants, and how many have a value."""
    rows = []
    for (d, gw), g in w.groupby(["duration_h", "gw"]):
        ok = g.dropna(subset=[REVENUE])
        c = g[is_central(g, central)][REVENUE]
        rows.append({"duration_h": d, "gw": gw, "central": float(c.iloc[0]) if len(c) else np.nan,
                     "min": ok[REVENUE].min(), "max": ok[REVENUE].max(), "variants_with_value": len(ok),
                     "variant_min": ok.loc[ok[REVENUE].idxmin(), "name"] if len(ok) else "",
                     "variant_max": ok.loc[ok[REVENUE].idxmax(), "name"] if len(ok) else ""})
    return pd.DataFrame(rows)


def fan_figure(fan: pd.DataFrame, window, in_window: list[int], thr: float, per_duration: int,
               out: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 5))
    for d, g in fan.groupby("duration_h"):
        colour = DURATION_COLOURS.get(float(d), INK_2)
        g = g.sort_values("gw")
        ax.fill_between(g["gw"], g["min"], g["max"], color=colour, alpha=0.15, linewidth=0)
        ax.plot(g["gw"], g["central"], color=colour, marker="o", markersize=5, linewidth=2,
                label=f"{d:g} h: central case, band = min-max over the variants")
        last = g.dropna(subset=["central"]).tail(1)
        if len(last):
            ax.annotate(f"{d:g} h", (last["gw"].iloc[0], last["central"].iloc[0]), xytext=(6, 0),
                        textcoords="offset points", va="center", fontsize=9, color=INK)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("GW of batteries installed in Spain (in total)", fontsize=9, color=INK_2)
    ax.set_ylabel(f"Revenue per MW, mean {span(window)} (k€/MW/year)", fontsize=9, color=INK_2)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    style(ax)
    note = (f"Band: min-max over the {per_duration} variants of each duration (storage already in the "
            "forecast x damping x horizon); a variant is left out at a GW where that fleet is already in the "
            "forecast in some year of the window.")
    if in_window:
        note += (f" Window includes extrapolation years (coverage < {thr:g}%): "
                 + ", ".join(map(str, in_window)) + ".")
    fig.text(0.01, 0.01, note, fontsize=7, color=INK_2, wrap=True)
    fig.suptitle(f"Revenue per MW against the fleet size, every variant (mean {span(window)})",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.07, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def trajectories_by_year(trajectories: dict, forced: list[str], years: list[int]) -> dict:
    """{label: GW per year (mean of the months)} of the trajectories to draw on the map.

    Non-illustrative trajectories with values are drawn by default; `forced` adds any (illustrative ones are
    labelled so). A trajectory that cannot be computed (values A FOURNIR) is skipped with a message.
    """
    months = [f"{y}-{m:02d}" for y in years for m in range(1, 13)]
    out = {}
    for name in sorted(trajectories):
        tr = trajectories[name]
        if bool(tr.get("illustrative")) and name not in forced:
            continue
        try:
            gw = trajectory_by_month(tr["gw"], months)
        except ValueError as e:
            if name in forced or not tr.get("illustrative"):
                print(f"Trajectory {name!r} not drawn: {e}")
            continue
        label = f"{name} (ILLUSTRATIVE, not a scenario)" if tr.get("illustrative") else name
        out[label] = pd.Series(gw, index=[int(m[:4]) for m in months]).groupby(level=0).mean()
    for name in set(forced) - set(trajectories):
        print(f"Trajectory {name!r} unknown (config forecast.trajectories)")
    return out


def edges(values) -> np.ndarray:
    """Cell edges around sorted centres (midpoints, half a step beyond the ends)."""
    v = np.asarray(values, float)
    if len(v) == 1:
        return np.array([v[0] - 0.5, v[0] + 0.5])
    mid = (v[:-1] + v[1:]) / 2
    return np.concatenate([[v[0] - (mid[0] - v[0])], mid, [v[-1] + (v[-1] - mid[-1])]])


def heatmap_figure(c: pd.DataFrame, extrapolation: list[int], trajectories: dict, thr: float,
                   out: Path) -> None:
    durations = sorted(c["duration_h"].unique())
    tables = {d: c[c["duration_h"] == d].pivot_table(index="gw", columns="year", values=REVENUE, dropna=False)
              for d in durations}
    vmax = max(float(np.nanmax(t.to_numpy())) for t in tables.values())
    norm = Normalize(0, vmax)
    levels = MaxNLocator(nbins=8).tick_values(0, vmax)[1:-1]
    fig, axes = plt.subplots(1, len(durations), figsize=(6.4 * len(durations), 5), sharey=True, squeeze=False)
    mesh = None
    for ax, d in zip(axes[0], durations, strict=True):
        t = tables[d]
        years, gws = t.columns.to_numpy(float), t.index.to_numpy(float)
        mesh = ax.pcolormesh(edges(years), edges(gws), t.to_numpy(), cmap=SEQUENTIAL, norm=norm,
                             shading="flat")
        if len(years) > 1 and len(gws) > 1:
            cs = ax.contour(years, gws, t.to_numpy(), levels=levels, colors=INK, linewidths=0.7)
            ax.clabel(cs, fmt="%g", fontsize=7)
        hatch_years(ax, [y for y in extrapolation if y in set(years.astype(int))], label=True, over=True)
        for (label, gw), colour in zip(trajectories.items(), [ORANGE, INK, GREY], strict=False):
            s = gw[gw.index.isin(years.astype(int))]
            ax.plot(s.index, s.to_numpy(), color=colour, linewidth=2, marker="o", markersize=4, label=label)
        if trajectories:
            ax.legend(frameon=False, fontsize=8, loc="upper left")
        ax.set_title(f"{d:g} h battery, central case", loc="left", fontsize=11, color=INK, pad=14)
        ax.set_xlabel("Year", fontsize=9, color=INK_2)
        ax.tick_params(colors=INK_2, labelsize=9)
    axes[0][0].set_ylabel("GW of batteries installed in Spain (in total)", fontsize=9, color=INK_2)
    cbar = fig.colorbar(mesh, ax=axes[0].tolist(), shrink=0.9)
    cbar.set_label("Revenue per MW (k€/MW/year); lines: equal revenue", fontsize=9, color=INK_2)
    note = (f"Hatched: extrapolation years (coverage of the training domain < {thr:g}%). "
            + ("Trajectories drawn as lines." if trajectories else
               "No trajectory drawn yet (config forecast.trajectories, values A FOURNIR)."))
    fig.text(0.01, 0.01, note, fontsize=7, color=INK_2)
    fig.suptitle("Revenue per MW by year and fleet size (no batteries in the forecast, α = 1, monthly LP)",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.savefig(out, dpi=150, facecolor="white", bbox_inches="tight")
    plt.close(fig)


def route_a_revenue(parquet: Path, gws: list[float], years: list[int], bat: Battery,
                    sim: dict) -> pd.DataFrame:
    """Revenue of 1 MW taking route A's price (gbm_delta) as given: one LP per month (see the header)."""
    cols = [f"gbm_delta_{g:g}GW" for g in gws]
    h = pd.read_parquet(parquet, columns=["timestamp_utc", *cols])
    local = h["timestamp_utc"].dt.tz_convert(TZ)
    h = h[local.dt.year.isin(years).to_numpy()]
    local = local[local.dt.year.isin(years)]
    month = local.dt.strftime("%Y-%m").to_numpy()
    day = local.dt.date.to_numpy()
    rows = []
    for m in pd.unique(month):
        idx = np.flatnonzero(month == m)
        ndays = len(set(day[idx]))
        cycles = bat.max_cycles_per_year * ndays / 365
        for g, col in zip(gws, cols, strict=True):
            margin, _, _ = plan_lp(h[col].to_numpy(float)[idx], np.ones(len(idx)), bat, cycles,
                                   float(sim["boundary_charge"]), float(sim["penalty_eur_mwh"]))
            rows.append({"year": int(m[:4]), "gw": g, "margin_eur": margin, "days": ndays})
    r = pd.DataFrame(rows).groupby(["year", "gw"])[["margin_eur", "days"]].sum().reset_index()
    r["revenue_route_a_keur_mw_year"] = eur_mw_day_to_keur_mw_year(r["margin_eur"] / r["days"])
    return r[["year", "gw", "revenue_route_a_keur_mw_year"]]


def model_table(c: pd.DataFrame, cfg: dict, case: dict, u: dict) -> pd.DataFrame | None:
    """Route A against route B per year and GW of uncertainty.model_check_gw (central case, 2 h)."""
    duration = float(u["tornado_duration_h"])
    folder = ROOT / cfg["forecast"]["output"] / case["name"]
    if not (folder / "forecast_adjusted.parquet").exists():
        print(f"Route A missing ({folder.relative_to(ROOT)}): run scripts/12_adjust_forecast.py; "
              "figure skipped")
        return None
    gws = [float(g) for g in u["model_check_gw"]]
    b = c[(c["duration_h"] == duration) & c["gw"].isin(gws)][["year", "gw", "spread_E", "spread_lp", REVENUE]]
    years = sorted(b["year"].unique())
    a = pd.read_csv(folder / "annual_summary.csv")
    a = a.assign(gw=a["gw"].astype(float))
    a = a[(a["model"] == "gbm_delta") & a["gw"].isin(gws)]
    bat = Battery(**{**cfg["battery"], "duration_hours": duration})
    print(f"Route A revenue: {len(years) * 12 * len(gws)} monthly LPs ...", flush=True)
    rev_a = route_a_revenue(folder / "forecast_adjusted.parquet", gws, years, bat, cfg["simulation_lp"])
    t = (b.rename(columns={"spread_lp": "spread_route_b", REVENUE: "revenue_route_b_keur_mw_year"})
         .merge(a[["year", "gw", "spread_adj"]].rename(columns={"spread_adj": "spread_route_a"}),
                on=["year", "gw"], how="left")
         .merge(rev_a, on=["year", "gw"], how="left"))
    ratio = t["revenue_route_a_keur_mw_year"] / t["revenue_route_b_keur_mw_year"]
    t["revenue_a_vs_b_pct"] = 100 * (ratio - 1)
    return t.sort_values(["gw", "year"]).reset_index(drop=True)


def model_figure(t: pd.DataFrame, coverage: pd.Series, extrapolation: list[int], thr: float,
                 out: Path) -> None:
    fig, axes = plt.subplots(3, 1, figsize=(10, 9), sharex=True, gridspec_kw={"height_ratios": [3, 3, 1.6]})
    gws = sorted(t["gw"].unique())
    colours = dict(zip(gws, RAMP[1:] if len(gws) <= 3 else RAMP, strict=False))
    base = t[t["gw"] == gws[0]]
    axes[0].plot(base["year"], base["spread_E"], color=INK, linewidth=2, marker="s", markersize=4)
    for g in gws:
        s = t[t["gw"] == g]
        for ax, b, a in ((axes[0], "spread_route_b", "spread_route_a"),
                         (axes[1], "revenue_route_b_keur_mw_year", "revenue_route_a_keur_mw_year")):
            ax.plot(s["year"], s[b], color=colours[g], linewidth=2, marker="o", markersize=4)
            ax.plot(s["year"], s[a], color=colours[g], linewidth=1.6, linestyle="--", marker="x",
                    markersize=5)
    axes[0].set_title("Mean daily spread (€/MWh)", loc="left", fontsize=10, color=INK)
    axes[1].set_title("Revenue per MW (k€/MW/year)", loc="left", fontsize=10, color=INK)
    years = coverage.index.to_numpy(int)
    years = years[(years >= t["year"].min()) & (years <= t["year"].max())]
    axes[2].plot(years, coverage.loc[years], color=INK_2, linewidth=2, marker="o", markersize=4)
    axes[2].axhline(thr, color=GREY, linestyle=":", linewidth=1.2)
    axes[2].set_ylim(0, 100)
    axes[2].set_title(f"Coverage of the training domain (% of hours, without combined cycles); dotted: "
                      f"{thr:g}%", loc="left", fontsize=10, color=INK)
    axes[2].set_xlabel("Year", fontsize=9, color=INK_2)
    for i, ax in enumerate(axes):
        hatch_years(ax, [y for y in extrapolation if y in set(years)], label=i == 0)
        style(ax)
    axes[2].set_xlim(t["year"].min() - 0.6, t["year"].max() + 0.6)
    axes[2].set_xticks(sorted(t["year"].unique()))
    handles = ([Line2D([], [], color=colours[g], linewidth=2, label=f"{g:g} GW") for g in gws]
               + [Line2D([], [], color=INK_2, linewidth=2, marker="o", label="Route B (LP + price response)"),
                  Line2D([], [], color=INK_2, linewidth=1.6, linestyle="--",
                         marker="x", label="Route A (emulator gbm Δ, price taker)"),
                  Line2D([], [], color=INK, linewidth=2, marker="s", label="ENGIE forecast (spread only)")])
    axes[0].legend(handles=handles, frameon=False, fontsize=8, ncol=2, loc="upper right")
    fig.suptitle("Model uncertainty: route A against route B (central case, 2 h); hatched = extrapolation",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def precision_table(c: pd.DataFrame, cfg: dict, u: dict) -> pd.DataFrame | None:
    """Central 2 h case against the same run with LP tranches twice finer (config uncertainty.precision)."""
    p = u.get("precision") or {}
    path = ROOT / cfg["forecast"]["lp_output"] / str(p.get("run")) / "annual_summary.csv"
    if not p or not path.exists():
        print(f"Precision run not found ({path.relative_to(ROOT)}): see fiches/16_uncertainty.md")
        return None
    fine = pd.read_csv(path).assign(gw=lambda x: x["fleet"].astype(float))
    ref = c[c["duration_h"] == float(u["tornado_duration_h"])]
    cols = [REVENUE, "equilibrium_gap_keur_mw_year"]
    t = ref[["year", "gw", *cols]].merge(fine[["year", "gw", *cols]], on=["year", "gw"],
                                         suffixes=("_ref", "_fine"))
    t = t[t["gw"].isin([float(g) for g in p["gw"]])]
    t["revenue_change_keur_mw_year"] = t[f"{REVENUE}_fine"] - t[f"{REVENUE}_ref"]
    t["revenue_change_pct"] = 100 * t["revenue_change_keur_mw_year"] / t[f"{REVENUE}_ref"]
    t.insert(2, "step_gw_ref", float(cfg["forecast"]["step_gw"]))
    t.insert(3, "step_gw_fine", float(p["step_gw"]))
    return t.reset_index(drop=True)


def fr(x: float, digits: int = 1) -> str:
    """Number in French notation (decimal comma)."""
    return f"{x:.{digits}f}".replace(".", ",") if np.isfinite(x) else "n.c."


def values_fr(lo: float, hi: float, digits: int = 1, sign: bool = False) -> str:
    """'de a à b', or the single value when they are equal (French notation)."""
    def f(x: float) -> str:
        return ("+" if sign and x > 0 else "") + fr(x, digits)

    return f(lo) if fr(lo, digits) == fr(hi, digits) else f"de {f(lo)} à {f(hi)}"


def claim_fr(k: str, c: dict, window) -> str:
    w = f"moyenne {span(window)}"
    if k == "1":
        return (f"Le revenu par MW à {c['drop_to_gw']:g} GW est inférieur d'au moins {c['drop_pct']:g} % à "
                f"celui à {c['drop_from_gw']:g} GW ({w})")
    if k == "1b":
        return (f"Le revenu par MW à {c['drop_to_gw']:g} GW est inférieur d'au moins {c['drop_pct']:g} % à "
                f"celui du plus petit parc calculé ({w})")
    if k == "2":
        small = " et ".join(f"{x:g}" for x in c["duration_small_gw"])
        return (f"La batterie de 4 h rapporte plus par MW que la 2 h à {small} GW, et moins à "
                f"{c['duration_large_gw']:g} GW ({w}) ; valeur = GW de bascule")
    if k == "3":
        return (f"Le revenu marginal du parc devient négatif dans la grille en {c['marginal_year']} ; "
                "valeur = GW au-delà duquel il est négatif")
    gw = k.split("(")[1].split(" ")[0]
    y1, y2 = c["install_years"]
    e1, e2 = y1 + c["install_span"] - 1, y2 + c["install_span"] - 1
    return (f"Un MW installé en {y1} gagne plus sur {y1}-{e1} qu'un MW installé en {y2} sur {y2}-{e2}, à "
            f"{gw} GW constants (sans actualisation) ; valeur = écart en k€/MW")


def summary_md(df, fan, points, claims, model, precision, coverage, extrapolation, window, u, runs) -> str:
    """Half a page in French for the team (confidential: figures from the ENGIE forecast)."""
    n, total = df["name"].nunique(), len(variants(u["factors"]))
    thr = float(u["coverage_threshold_pct"])
    lines = ["# Synthèse des incertitudes (phase 5)", "",
             "CONFIDENTIEL : chiffres tirés de la prévision ENGIE, usage interne. Généré par "
             f"`scripts/16_uncertainty.py` le {date.today():%d/%m/%Y}, à partir de {n} variantes sur {total} "
             f"(`{shown(runs)}`), années {df['year'].min()} à {df['year'].max()}.", "",
             f"## Chiffres clés : revenu par MW, moyenne {span(window)} (k€/MW/an)", "",
             "Cas central (pas de batteries dans la prévision, α = 1, LP au mois) et, entre crochets, "
             "le minimum et le maximum sur les variantes.", "",
             "| GW installés | 2 h | 4 h |", "|---|---|---|"]
    for gw in (1, 5, 10, 17):
        cells = []
        for d in (2.0, 4.0):
            r = fan[(fan["gw"] == gw) & (fan["duration_h"] == d)]
            cells.append("n.c." if r.empty else
                         f"{fr(r['central'].iloc[0])} [{fr(r['min'].iloc[0])} ; {fr(r['max'].iloc[0])}]")
        lines.append(f"| {gw} | {cells[0]} | {cells[1]} |")
    lines += ["", "## Ce qui pèse le plus (tornade, batterie de 2 h)", ""]
    for p in points:
        if p["table"] is None:
            lines.append(f"- {p['gw']:g} GW en {p['year']} : non calculé.")
            continue
        t, c = p["table"], p["centre"]
        top = t.iloc[0]
        rest = " ; ".join(f"{FACTOR_FR[r['factor']]} ({fr(r['width'])} k€/MW/an)"
                          for _, r in t.iloc[1:].iterrows())
        low_coverage = np.isfinite(p["coverage"]) and p["coverage"] < thr
        flag = f" Année en extrapolation (couverture {fr(p['coverage'], 0)} %)." if low_coverage else ""
        lines.append(f"- {p['gw']:g} GW en {p['year']} : revenu central {fr(c)} k€/MW/an. Le facteur le plus "
                     f"influent est **{FACTOR_FR[top['factor']]}** : de {fr(top['low'])} à "
                     f"{fr(top['high'])} (amplitude {fr(top['width'])} k€/MW/an, soit "
                     f"{fr(100 * top['width'] / c, 0)} % du central). Ensuite : {rest}.{flag}")
    robust = claims[claims["status"] == "robust"]
    unknown = claims[claims["status"] == "not evaluable"]
    other = claims[~claims["status"].isin(["robust", "not evaluable"])]
    lines += ["", f"## Conclusions robustes (vraies dans toutes les variantes ; {n} sur {total} calculées)",
              ""]
    for _, r in robust.iterrows():
        lines.append(f"- {claim_fr(r['claim'], u['claims'], window)} : vraie dans "
                     f"{r['true']}/{r['variants']} ; valeurs {values_fr(r['value_min'], r['value_max'])}.")
    if robust.empty:
        lines.append("- Aucune.")
    lines += ["", "## Conclusions qui dépendent d'un facteur", ""]
    for _, r in other.iterrows():
        status = r["status"]
        for f in FACTORS:
            status = status.replace(f, FACTOR_FR[f])
        status = status.replace("depends on mainly", "dépend surtout de").replace("depends on", "dépend de")
        status = (status.replace("false in every evaluable variant", "fausse partout où elle est évaluable")
                  .replace("true in every evaluable variant", "vraie partout où elle est évaluable")
                  .replace(": ", " : ")
                  .replace("not evaluable in", "non évaluable dans").replace("not evaluable", "non évaluable")
                  .replace("no single factor", "aucun facteur seul"))
        lines.append(f"- {claim_fr(r['claim'], u['claims'], window)} : vraie dans "
                     f"{r['true']}/{r['variants']} (évaluable dans {r['evaluable']}) ; {status} ; valeurs "
                     f"{values_fr(r['value_min'], r['value_max'])}.")
    if other.empty:
        lines.append("- Aucune.")
    if len(unknown):
        lines += ["", "## Conclusions non évaluables avec ces résultats", ""]
        lines += [f"- {claim_fr(r['claim'], u['claims'], window)} : années ou parcs non calculés."
                  for _, r in unknown.iterrows()]
    lines += ["", "## Incertitude de modèle et précision", ""]
    if extrapolation:
        gaps = len(extrapolation) != extrapolation[-1] - extrapolation[0] + 1
        lines.append(f"- Années en extrapolation (couverture du domaine < {thr:g} %) : {extrapolation[0]} à "
                     f"{extrapolation[-1]}{' (non contiguës)' if gaps else ''}.")
    if model is not None and len(model):
        after = model[model["year"] > window[1]]
        when = f" après {window[1]}" if len(after) else ""
        for g, s in (after if len(after) else model).groupby("gw"):
            pct = s["revenue_a_vs_b_pct"]
            lines.append(f"- Route A contre route B à {g:g} GW{when} : revenu de la route A "
                         f"{values_fr(pct.min(), pct.max(), 0, sign=True)} % par rapport à la route B.")
    if precision is not None and len(precision):
        where = ", ".join(f"{g:g} GW en {y}" for y, g in zip(precision["year"], precision["gw"], strict=True))
        change = precision["revenue_change_pct"]
        lines.append(f"- Tranches deux fois plus fines ({precision['step_gw_fine'].iloc[0]:g} GW) : le "
                     f"revenu bouge {values_fr(change.min(), change.max(), sign=True)} % ({where}).")
    lines += ["", "## À garder en tête", "",
              "- B(t) « estimé » est une borne haute supposée : le déficit du bilan peut venir d'une "
              "production absente du fichier. La réponse du prix, apprise sur un marché presque sans "
              "batteries, surestime probablement l'effet de chaque GW ajouté quand la prévision contient "
              "déjà du stockage.",
              "- α est une sensibilité, pas une estimation. Le LP au mois suppose une prévision parfaite "
              "(plafond de revenu).",
              "- Les seuils des conclusions (50 %, 1 et 5 GW, etc.) sont des choix de formulation "
              "(`config uncertainty.claims`).", ""]
    return "\n".join(lines)

if __name__ == "__main__":
    main()
