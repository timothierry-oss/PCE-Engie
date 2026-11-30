"""Profitability of batteries on ENGIE's forecast: average and marginal revenue, break-even, NPV.

    uv run python scripts/15_profitability.py                  # base case, duration of config battery
    uv run python scripts/15_profitability.py --duration 4 --case base_case
    uv run python scripts/15_profitability.py --uncertainty    # max supportable cost, every variant (phase 5)

Reads the outputs of the reference chain (scripts/14_lp_forecast.py) for the same case and duration:
the constant GW grid (forecast_lp/<case>_<duration>h_grid/) for the revenues and the break-even, and the
trajectories already run (forecast_lp/<case>_<duration>h_<trajectory>/) for the NPV by commissioning year.
Formulas and definitions (average vs marginal revenue, truncated NPV): header of pce68.economics.

Costs come from config economics and are null until a source is given ("A FOURNIR"). While any is null the
script computes and plots ONLY the revenues, and says which steps were skipped and why.

CONFIDENTIAL (derived from the ENGIE forecast): outputs in data/processed/profitability/<case>_<duration>h/
(ignored by git), texts in English:

    revenues_by_gw.csv          per year and GW: average and marginal revenue per MW (k€/MW/year, €/MW/day)
    break_even.csv              per year and cost case (low/central/high): annualised cost and the GW where
                                the average and the marginal revenue fall below it (only with costs)
    npv.csv                     per trajectory, commissioning year and cost case: NPV of 1 MW (with costs)
    marginal_vs_cost.png        average and marginal revenue against GW installed (and costs, if given)
    npv_by_install_year.png     NPV of 1 MW against the commissioning year (only with costs and trajectories)
    max_supportable_cost.csv    per commissioning year (economics.install_years), GW, discount rate and
                                lifetime of economics.calculation_grid: the largest total cost (capex +
                                present value of the fixed costs, k€/MW = €/kW at commissioning) 1 MW can
                                bear and break even; years of life covered by the forecast (ends in 2040)
    max_supportable_cost.png    the same against the commissioning year, with the published costs of
                                economics.published_costs as horizontal bands (with their source) if any

Maximum supportable cost (phase 5.4, pce68.economics.max_supportable_cost): no cost is needed. The discount
rates, lifetimes and degradation of economics.calculation_grid are CALCULATION ASSUMPTIONS, NOT DATA (grid
agreed with Paul on 29/11/2026); the published costs are put on the same footing (pce68.economics.pv_cost).

--uncertainty: the maximum supportable cost for every finished variant of the uncertainty grid
(scripts/run_uncertainty.py; --runs for another folder, e.g. the 2027 test), both durations, in
data/processed/profitability/uncertainty/: max_supportable_cost.csv (one row per variant, commissioning
year, GW, rate and lifetime) and max_supportable_cost_<duration>h.png (central variant, min-max over the
variants).
"""

from __future__ import annotations

import argparse
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

from pce68.economics import (
    annualised_cost,
    break_even_gw,
    cost_band,
    marginal_revenue,
    max_supportable_cost,
    npv_1mw,
)
from pce68.model.forecast import select_case
from pce68.uncertainty import FACTORS, is_central, load_runs
from pce68.units import DAYS_PER_YEAR

ROOT = Path(__file__).resolve().parents[1]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
BLUE, ORANGE = "#2a78d6", "#eb6834"
COST_CASES = ("low", "central", "high")
FIGURE_YEARS = (2027, 2030, 2035, 2040)
SUPPORTABLE_GW = (1, 5, 10, 17)          # fleet sizes drawn on the maximum-supportable-cost figure
RAMP = ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]
REVENUE = "revenue_equilibrium_keur_mw_year"


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def cost_cases(eco: dict, duration: float) -> tuple[dict, list[str]]:
    """{case: annualised cost k€/MW/year} for the cost cases that are complete, and what is missing."""
    costs = (eco.get("costs") or {}).get(int(duration) if float(duration).is_integer() else duration)
    missing = []
    if costs is None:
        return {}, [f"economics.costs.{duration:g} (no costs for {duration:g} h batteries)"]
    for key in ("lifetime_years", "discount_rate"):
        if eco.get(key) is None:
            missing.append(f"economics.{key}")
    out = {}
    for c in COST_CASES:
        capex, fom = costs["capex_eur_kw"].get(c), costs["fixed_om_eur_kw_year"].get(c)
        if capex is None or fom is None:
            missing.append(f"economics.costs.{duration:g}.{{capex_eur_kw, fixed_om_eur_kw_year}}.{c}")
        elif not missing:
            out[c] = annualised_cost(capex, fom, eco["discount_rate"], int(eco["lifetime_years"]))
    return out, sorted(set(missing))


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    fc, eco = cfg["forecast"], cfg["economics"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", help="forecast case of config forecast.cases (default: the first one)")
    ap.add_argument("--duration", type=float, default=float(cfg["battery"]["duration_hours"]))
    ap.add_argument("--uncertainty", action="store_true",
                    help="maximum supportable cost of every variant of the uncertainty grid (phase 5)")
    ap.add_argument("--runs", help="folder of the uncertainty runs (default: config uncertainty.runs)")
    args = ap.parse_args()
    if args.uncertainty:
        uncertainty_costs(cfg, ROOT / (args.runs or cfg["uncertainty"]["runs"]))
        return
    case = select_case(fc, args.case)
    prefix = f"{case['name']}_{args.duration:g}h"
    lp = ROOT / fc["lp_output"]
    grid_path = lp / f"{prefix}_grid" / "annual_summary.csv"
    if not grid_path.exists():
        raise SystemExit(f"{grid_path.relative_to(ROOT)} is missing: run scripts/14_lp_forecast.py "
                         f"--case {case['name']} --duration {args.duration:g} first")
    out = ROOT / "data" / "processed" / "profitability" / prefix
    out.mkdir(parents=True, exist_ok=True)

    grid = pd.read_csv(grid_path)
    grid["gw"] = grid["fleet"].astype(float)
    rows = []
    for year, g in grid.groupby("year"):
        m = marginal_revenue(g["gw"], g["revenue_equilibrium_keur_mw_year"])
        avg = g.set_index("gw")["revenue_equilibrium_keur_mw_year"]
        for _, r in m.iterrows():
            rows.append({"year": year, "gw": r["gw_to"], "average_revenue_keur_mw_year": avg[r["gw_to"]],
                         "marginal_revenue_keur_mw_year": r["marginal_revenue"],
                         "marginal_segment": f"{r['gw_from']:g}-{r['gw_to']:g} GW"})
    rev = pd.DataFrame(rows)
    for c in ("average", "marginal"):
        rev[f"{c}_revenue_eur_mw_day"] = rev[f"{c}_revenue_keur_mw_year"] * 1000 / DAYS_PER_YEAR
    price_taker = grid.groupby("year")["revenue_price_taker_keur_mw_year"].first()
    rev["price_taker_revenue_keur_mw_year"] = rev["year"].map(price_taker)
    rev.insert(0, "variant", prefix)
    rev.to_csv(out / "revenues_by_gw.csv", index=False, float_format="%.3f")

    costs, missing = cost_cases(eco, args.duration)
    skipped = []
    if missing:
        skipped.append("break-even and NPV skipped: missing " + "; ".join(missing) + " (A FOURNIR)")
    else:
        be = []
        for year, g in rev.groupby("year"):
            for c, cost in costs.items():
                x_avg, s_avg = break_even_gw(g["gw"], g["average_revenue_keur_mw_year"], cost)
                x_mar, s_mar = break_even_gw(g["gw"], g["marginal_revenue_keur_mw_year"], cost)
                be.append({"year": year, "cost_case": c, "annualised_cost_keur_mw_year": cost,
                           "break_even_gw_average": x_avg, "status_average": s_avg,
                           "break_even_gw_marginal": x_mar, "status_marginal": s_mar})
        pd.DataFrame(be).to_csv(out / "break_even.csv", index=False, float_format="%.3f")
        npv_table(cfg, eco, lp, prefix, args.duration, out, skipped)

    revenue_figure(rev, costs, prefix, skipped, out / "marginal_vs_cost.png")
    grid_calc = calculation_grid(eco)
    if grid_calc is None:
        skipped.append("maximum supportable cost skipped: economics.calculation_grid is empty")
    else:
        sup = supportable_table(grid[["year", "fleet", REVENUE]], eco, grid_calc, {"variant": prefix})
        sup.to_csv(out / "max_supportable_cost.csv", index=False, float_format="%.2f")
        supportable_figure(sup, None, published_bands(eco, args.duration, grid_calc), grid_calc,
                           f"Maximum supportable cost of 1 MW ({prefix})", out / "max_supportable_cost.png")
        print_supportable(sup, grid_calc)
    print(f"Revenues per MW ({prefix}), k€/MW/year, average | marginal:")
    view = rev[rev["year"].isin(FIGURE_YEARS)].pivot(index="gw", columns="year",
                                                     values=["average_revenue_keur_mw_year",
                                                             "marginal_revenue_keur_mw_year"])
    pd.set_option("display.width", 220)
    print(view.round(1).to_string())
    for s in skipped:
        print("SKIPPED:", s)
    print(f"\nSaved to {out.relative_to(ROOT)}/ (ignored by git)")


def npv_table(cfg, eco, lp: Path, prefix: str, duration: float, out: Path, skipped: list[str]) -> None:
    """NPV of 1 MW per trajectory already run, commissioning year and cost case (+ figure)."""
    if eco.get("degradation_per_year") is None:
        skipped.append("NPV skipped: missing economics.degradation_per_year (A FOURNIR)")
        return
    trajectories = cfg["forecast"].get("trajectories") or {}
    costs = eco["costs"][int(duration) if float(duration).is_integer() else duration]
    capex_by_year = eco.get("capex_by_install_year") or {}
    rows = []
    for name, tr in trajectories.items():
        path = lp / f"{prefix}_{name}" / "annual_summary.csv"
        if not path.exists():
            skipped.append(f"NPV of trajectory {name!r} skipped: run "
                           f"scripts/14_lp_forecast.py --scenario {name}")
            continue
        s = pd.read_csv(path).set_index("year")["revenue_equilibrium_keur_mw_year"].to_dict()
        for year in eco["install_years"]:
            for c in COST_CASES:
                capex = capex_by_year.get(year, costs["capex_eur_kw"][c]) if c == "central" else \
                    costs["capex_eur_kw"][c]
                v, n = npv_1mw(year, s, capex, costs["fixed_om_eur_kw_year"][c], eco["discount_rate"],
                               int(eco["lifetime_years"]), eco["degradation_per_year"],
                               eco.get("revenue_after_forecast_eur_mw_day"), eco["npv_reference_year"])
                rows.append({"scenario": name, "illustrative": bool(tr.get("illustrative")),
                             "install_year": year, "cost_case": c, "npv_keur_mw": v, "years_counted": n,
                             "truncated": n < int(eco["lifetime_years"]),
                             "reference_year": eco["npv_reference_year"]})
    if not rows:
        return
    npv = pd.DataFrame(rows)
    npv.to_csv(out / "npv.csv", index=False, float_format="%.2f")
    fig, ax = plt.subplots(figsize=(8, 4.4))
    for name, g in npv[npv["cost_case"] == "central"].groupby("scenario"):
        label = f"{name} (ILLUSTRATIVE)" if g["illustrative"].iloc[0] else name
        ax.plot(g["install_year"], g["npv_keur_mw"], marker="o", linewidth=2, label=label)
    ax.axhline(0, color=GREY, linewidth=1)
    ax.set_title(f"NPV of 1 MW by commissioning year (k€/MW, at {eco['npv_reference_year']}), central costs",
                 loc="left", fontsize=11, color=INK)
    if npv["truncated"].any():
        ax.text(0.01, -0.18, "Truncated at the end of the forecast for late commissioning years (no revenue "
                "assumed after it).", transform=ax.transAxes, fontsize=8, color=INK_2)
    ax.legend(frameon=False, fontsize=8)
    style(ax)
    fig.tight_layout()
    fig.savefig(out / "npv_by_install_year.png", dpi=150, facecolor="white")
    plt.close(fig)


def revenue_figure(rev: pd.DataFrame, costs: dict, prefix: str, skipped: list[str], out: Path) -> None:
    years = [y for y in FIGURE_YEARS if y in set(rev["year"])] or sorted(set(rev["year"]))[:4]
    fig, axes = plt.subplots(1, len(years), figsize=(4.2 * len(years), 4.4), sharey=True, squeeze=False)
    for ax, y in zip(axes[0], years, strict=True):
        g = rev[rev["year"] == y].sort_values("gw")
        ax.plot(g["gw"], g["average_revenue_keur_mw_year"], color=BLUE, marker="o", markersize=4, linewidth=2,
                label="Average revenue per MW (what a new MW earns)")
        edges = np.concatenate([[0.0], g["gw"].to_numpy()])
        ax.stairs(g["marginal_revenue_keur_mw_year"].to_numpy(), edges, baseline=None, color=ORANGE,
                  linewidth=2, label="Marginal revenue (net of the loss imposed on the fleet)")
        for c, cost in costs.items():
            ax.axhline(cost, color=INK if c == "central" else GREY, linestyle="-" if c == "central" else ":",
                       linewidth=1.4, label=f"Annualised cost, {c}")
        ax.axhline(0, color=GREY, linewidth=0.8)
        ax.set_title(str(y), loc="left", fontsize=11, color=INK)
        ax.set_xlabel("GW of batteries installed in Spain", fontsize=9, color=INK_2)
        style(ax)
    axes[0][0].set_ylabel("k€/MW/year", fontsize=9, color=INK_2)
    axes[0][0].legend(frameon=False, fontsize=7, loc="upper right")
    fig.suptitle(f"Revenue of a MW of battery against the fleet size ({prefix})", x=0.01, ha="left",
                 fontsize=12, color=INK)
    if skipped:
        fig.text(0.01, 0.01, "No cost shown: costs not provided yet (config economics, A FOURNIR).",
                 fontsize=8, color=INK_2)
    fig.tight_layout(rect=(0, 0.04, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)



def calculation_grid(eco: dict) -> tuple[list[float], list[int], float] | None:
    """(discount rates, lifetimes, degradation) of config economics.calculation_grid, or None if empty."""
    g = eco.get("calculation_grid") or {}
    rates, lives = g.get("discount_rates"), g.get("lifetimes_years")
    if not rates or not lives:
        return None
    return [float(r) for r in rates], [int(n) for n in lives], float(g.get("degradation_per_year") or 0.0)


def supportable_table(summary: pd.DataFrame, eco: dict, grid_calc, labels: dict) -> pd.DataFrame:
    """Maximum supportable cost per fleet, commissioning year, rate and lifetime, for one run of script 14.

    `summary`: year, fleet and revenue per MW (k€/MW/year) of the run; `labels`: columns added to every row.
    """
    rates, lives, degradation = grid_calc
    last = int(summary["year"].max())
    rows = []
    for fleet, g in summary.groupby("fleet", sort=False):
        rev = g.set_index("year")[REVENUE].to_dict()
        for year in eco["install_years"]:
            for rate in rates:
                for life in lives:
                    v, n = max_supportable_cost(int(year), rev, rate, life, degradation,
                                                eco.get("revenue_after_forecast_eur_mw_day"))
                    rows.append({**labels, "install_year": int(year), "gw": float(fleet),
                                 "discount_rate": rate, "lifetime_years": life,
                                 "degradation_per_year": degradation, "max_supportable_cost_keur_mw": v,
                                 "years_covered": n, "last_forecast_year": last, "truncated": n < life})
    return pd.DataFrame(rows)


def published_bands(eco: dict, duration: float, grid_calc) -> list[dict]:
    """Published costs for this duration on the footing of the maximum supportable cost, per lifetime.

    One item per source: {label, lifetime: (low, high)} = capex + present value of the fixed O&M over the
    lifetime, at the lowest and highest rate of the calculation grid.
    """
    rates, lives, _ = grid_calc
    out = []
    for c in eco.get("published_costs") or []:
        if float(c.get("duration_h", -1)) != float(duration):
            continue
        out.append({"label": f"{c['source']} ({c.get('year', 'n.d.')})", "url": c.get("url"),
                    **{n: cost_band(c["capex_eur_kw"], c["fixed_om_eur_kw_year"], rates, n) for n in lives}})
    return out


def supportable_figure(sup: pd.DataFrame, central: pd.Series | None, bands: list[dict], grid_calc,
                       title: str, out: Path) -> None:
    """Maximum supportable cost against the commissioning year: one panel per lifetime, one line per GW.

    Line = middle discount rate (and the central variant if `central` selects rows); band = range over the
    rates (one run) or over the variants at the middle rate (several runs, `central` given).
    """
    rates, lives, degradation = grid_calc
    mid = rates[len(rates) // 2]
    fig, axes = plt.subplots(1, len(lives), figsize=(5.6 * len(lives), 4.6), sharey=True, squeeze=False)
    gws = [g for g in SUPPORTABLE_GW if g in set(sup["gw"])]
    for ax, life in zip(axes[0], lives, strict=True):
        s = sup[sup["lifetime_years"] == life]
        for gw, colour in zip(gws, RAMP, strict=False):
            g = s[s["gw"] == gw]
            if central is None:
                line = g[g["discount_rate"] == mid].set_index("install_year")["max_supportable_cost_keur_mw"]
                spread = g.groupby("install_year")["max_supportable_cost_keur_mw"]
            else:
                at_mid = g[g["discount_rate"] == mid]
                line = (at_mid[central.loc[at_mid.index]].set_index("install_year")
                        ["max_supportable_cost_keur_mw"])
                spread = at_mid.groupby("install_year")["max_supportable_cost_keur_mw"]
            ax.fill_between(spread.min().index, spread.min(), spread.max(), color=colour, alpha=0.15,
                            linewidth=0)
            ax.plot(line.index, line, color=colour, marker="o", markersize=4, linewidth=2, label=f"{gw:g} GW")
        covered = s.groupby("install_year")["years_covered"].max()
        for year, n in covered.items():
            if n < life:
                ax.annotate(f"{n}/{life} y", (year, 0), xytext=(0, 4), textcoords="offset points",
                            ha="center", fontsize=7, color=INK_2)
        for b in bands:
            lo, hi = b[life]
            ax.axhspan(lo, hi, color=GREY, alpha=0.18, linewidth=0)
            ax.text(0.99, hi, b["label"], transform=ax.get_yaxis_transform(), ha="right", va="bottom",
                    fontsize=7, color=INK_2)
        ax.set_title(f"Lifetime {life} years", loc="left", fontsize=11, color=INK)
        ax.set_xlabel("Commissioning year", fontsize=9, color=INK_2)
        style(ax)
    axes[0][0].set_ylim(bottom=0)  # once every panel is drawn (shared axis)
    axes[0][0].set_ylabel("Maximum total cost, k€/MW (= €/kW) at commissioning", fontsize=9, color=INK_2)
    axes[0][0].legend(frameon=False, fontsize=8, loc="upper right")
    band = (f"range of discount rates ({', '.join(f'{r:.0%}' for r in rates)})" if central is None else
            f"min-max over the variants at {mid:.0%}, leaving out a variant whose fleet is already in the "
            "forecast in a year of life")
    note = (f"Line: discount rate {mid:.0%} (real){'' if central is None else ', central variant'}; band: "
            f"{band}. Degradation {degradation:g}/year. CALCULATION "
            "ASSUMPTIONS, not data. 'n/L y': years of life covered by the forecast (revenues stop at its "
            "end).")
    note += (" Grey bands: published costs (capex + discounted fixed O&M)." if bands else
             " No published cost given yet (config economics.published_costs).")
    fig.text(0.01, 0.01, textwrap.fill(note, 75 * len(lives)), fontsize=7, color=INK_2)
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout(rect=(0, 0.06, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def print_supportable(sup: pd.DataFrame, grid_calc) -> None:
    rates, lives, _ = grid_calc
    mid = rates[len(rates) // 2]
    view = sup[(sup["discount_rate"] == mid) & sup["gw"].isin(SUPPORTABLE_GW)]
    table = view.pivot_table(index=["lifetime_years", "gw"], columns="install_year",
                             values="max_supportable_cost_keur_mw")
    print(f"\nMaximum supportable cost of 1 MW, k€/MW at commissioning, rate {mid:.0%} "
          "(calculation assumption):")
    print(table.round(0).to_string())
    cov = view.groupby(["lifetime_years", "install_year"])["years_covered"].max().unstack()
    print("Years of life covered by the forecast:")
    print(cov.to_string())


def uncertainty_costs(cfg: dict, runs: Path) -> None:
    """Maximum supportable cost of every finished variant of the uncertainty grid (phase 5)."""
    eco = cfg["economics"]
    grid_calc = calculation_grid(eco)
    if grid_calc is None:
        raise SystemExit("economics.calculation_grid is empty: nothing to compute")
    df = load_runs(runs)
    name = "uncertainty" + runs.name.removeprefix("uncertainty")   # uncertainty_y2027 for the 2027 test
    out = ROOT / "data" / "processed" / "profitability" / name
    out.mkdir(parents=True, exist_ok=True)
    parts = []
    for name, g in df.groupby("name", sort=False):
        labels = {"variant": name, **{f: g[f].iloc[0] for f in FACTORS}}
        parts.append(supportable_table(g[["year", "fleet", REVENUE]], eco, grid_calc, labels))
    sup = pd.concat(parts, ignore_index=True)
    sup.to_csv(out / "max_supportable_cost.csv", index=False, float_format="%.2f")
    central = is_central(sup, cfg["uncertainty"]["central"])
    for d, s in sup.groupby("duration_h"):
        supportable_figure(s, central, published_bands(eco, d, grid_calc), grid_calc,
                           f"Maximum supportable cost of 1 MW, {d:g} h, {s['variant'].nunique()} variants",
                           out / f"max_supportable_cost_{d:g}h.png")
        print(f"\n{d:g} h, central variant:")
        print_supportable(s[central.loc[s.index]], grid_calc)
    print(f"\n{sup['variant'].nunique()} variants. Saved to {out.relative_to(ROOT)}/ (ignored by git)")


if __name__ == "__main__":
    main()
