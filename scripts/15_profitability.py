"""Profitability of batteries on ENGIE's forecast: average and marginal revenue, break-even, NPV.

    uv run python scripts/15_profitability.py                  # base case, duration of config battery
    uv run python scripts/15_profitability.py --duration 4 --case base_case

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
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

from pce68.economics import annualised_cost, break_even_gw, marginal_revenue, npv_1mw
from pce68.model.forecast import select_case
from pce68.units import DAYS_PER_YEAR

ROOT = Path(__file__).resolve().parents[1]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
BLUE, ORANGE = "#2a78d6", "#eb6834"
COST_CASES = ("low", "central", "high")
FIGURE_YEARS = (2027, 2030, 2035, 2040)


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
    args = ap.parse_args()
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


if __name__ == "__main__":
    main()
