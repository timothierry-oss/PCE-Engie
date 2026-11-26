"""Stage 2 of the BESS-cannibalization document: learn y = p^X / p0 = f(t, X, z), validated out of sample.

    uv run python scripts/10_impact_model.py                   # parameters: config/base.yaml, model
    uv run python scripts/10_impact_model.py --models ridge    # only the ridge regression (fast)
    uv run python scripts/10_impact_model.py --targets delta   # only the additive variant delta = p^X - p0
    uv run python scripts/10_impact_model.py --periods 2026-01-01:2026-11-12  # another training

Needs the panel of scripts/08_simulate_grid.py, data/processed/fundamentals.parquet (07) and
data/processed/fuels.parquet (09). Models and assumptions in pce68.model.impact.

Validation: each month is predicted by a model trained without that month. Outputs (YYYYMMDD = period of the
grid):

    reports/model/metrics_*.csv         errors on y and on price (p^ = y^ * p0), per model
    reports/model/by_gw_*.csv           per power: mean price, 2 h spread and fleet revenue, simulated,
                                        predicted and without impact (y = 1)
    reports/model/model_gw_*.png        spread and revenue against the power
    reports/model/model_by_hour_*.png   mean price by hour with 5 and 17 GW
    reports/model/coefficients_ridge_*.csv  coefficients of the final ridge (effect per variable)
    data/processed/cv_predictions_*.parquet out-of-sample predictions, row by row
    data/processed/impact_model_*.joblib    models trained on the whole period (stage 3)

Texts of figures and CSV in English, like the deliverable.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

from pce68.dispatch.battery import Battery
from pce68.model.impact import (
    TZ,
    GBMDelta,
    GBMImpact,
    RidgeDelta,
    RidgeImpact,
    by_gw,
    error_metrics,
    learning_table,
    monthly_cv,
    parse_periods,
    periods_suffix,
    price_of,
    z_columns,
)

ROOT = Path(__file__).resolve().parents[1]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
# source -> (colour, line style, label); simulated in ink (reference), models in categorical order
STYLE = {
    "simulated": (INK, "-", "Simulated (curve shift)"),
    "ridge_p0sq": ("#2a78d6", "-", "Ridge, weighted by p0² (out of sample)"),
    "gbm_p0sq": ("#eb6834", "-", "Gradient boosting, weighted by p0² (out of sample)"),
    "ridge_delta": ("#7a4fd0", "-", "Ridge, additive target Δ = p^X − p0 (out of sample)"),
    "gbm_delta": ("#c2185b", "-", "Gradient boosting, additive target Δ = p^X − p0 (out of sample)"),
    "ridge": ("#1baf7a", "-", "Ridge, unweighted (out of sample)"),
    "gbm": ("#eda100", "-", "Gradient boosting, unweighted (out of sample)"),
    "no_impact": (GREY, "--", "No impact (y = 1)"),
}
SUFFIX = {"none": "", "p0_squared": "_p0sq"}


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def gw_figure(pg: pd.DataFrame, sources: list[str], title: str, out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    col_sp = [c for c in pg.columns if c.startswith("spread_")][0]
    for ax, col, name in ((axes[0], col_sp, "Mean daily 2 h spread (€/MWh)"),
                          (axes[1], "revenue_eur_mw_day", "Fleet revenue (€/MW/day)")):
        for f in sources:
            s = pg[pg["source"] == f]
            colour, ls, label = STYLE[f]
            ax.plot(s["gw"], s[col], color=colour, linestyle=ls, linewidth=2, marker="o", markersize=5,
                    label=label)
        ax.set_title(name, loc="left", fontsize=11, color=INK)
        ax.set_xlabel("Installed battery power in Spain (GW)", fontsize=9, color=INK_2)
        style(ax)
    axes[1].text(0, -0.2, "Revenue: simulated fleet schedule valued at each set of prices",
                 transform=axes[1].transAxes, fontsize=8, color=INK_2)
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle(f"Learned price-impact model vs simulator, {title}", x=0.01, ha="left", fontsize=12,
                 color=INK)
    fig.tight_layout()
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def hour_figure(t: pd.DataFrame, preds: pd.DataFrame, names: list[str], gws: list[float], title: str,
                out: Path) -> None:
    hour = t["timestamp_utc"].dt.tz_convert(TZ).dt.hour
    fig, axes = plt.subplots(1, len(gws), figsize=(5.5 * len(gws), 4.4), sharey=True)
    for ax, g in zip(np.atleast_1d(axes), gws, strict=True):
        m = (t["gw"] == g).to_numpy()
        series = {"no_impact": t.loc[m, "p0"], "simulated": t.loc[m, "fleet_price"]}
        for n in names:
            series[n] = pd.Series(price_of(t, preds, n)[m], index=t.index[m])
        for f in ("no_impact", "simulated", *names):
            colour, ls, label = STYLE[f]
            mean = series[f].groupby(hour[m]).mean()
            ax.plot(mean.index, mean.values, color=colour, linestyle=ls, linewidth=2, label=label)
        ax.set_title(f"{g:g} GW", loc="left", fontsize=11, color=INK)
        ax.set_xticks(range(0, 24, 3))
        ax.set_xlabel("Hour of day (local time)", fontsize=9, color=INK_2)
        style(ax)
    np.atleast_1d(axes)[0].set_ylabel("Mean day-ahead price (€/MWh)", fontsize=9, color=INK_2)
    np.atleast_1d(axes)[0].legend(frameon=False, fontsize=8)
    fig.suptitle(f"Mean price by hour: simulated vs learned model, {title}", x=0.01, ha="left",
                 fontsize=12, color=INK)
    fig.tight_layout()
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def ridge_coefficients(m: RidgeImpact) -> pd.DataFrame:
    """Coefficients of the final ridge: effect of each variable of phi(z) on y, in x and in x^2."""
    names = ([f"hour_{h:02d}" for h in range(24)]
             + [f"p0_spline_{k}" for k in range(m.splines_.n_features_out_)]
             + [f"{c} (standardised)" for c in m.continuous])
    coef = m.ridge_.coef_
    n = len(names)
    return pd.DataFrame({"feature": names, "coef_x": coef[:n], "coef_x2": coef[n:]})


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    grid, mod = cfg["grid"], cfg["model"]
    p = argparse.ArgumentParser()
    p.add_argument("--models", nargs="+", default=["ridge", "gbm"], choices=["ridge", "gbm"])
    p.add_argument("--weightings", nargs="+", default=list(mod["weightings"]), choices=list(SUFFIX),
                   help="none = least squares on y; p0_squared = weights p0^2 (price error)")
    p.add_argument("--targets", nargs="+", default=["ratio", "delta"], choices=["ratio", "delta"],
                   help="ratio = y = p^X / p0 (client document); delta = p^X - p0 in €/MWh")
    p.add_argument("--periods", nargs="+", metavar="START:END",
                   help="training periods (YYYY-MM-DD:YYYY-MM-DD), instead of model.periods; "
                        "one panel of scripts/08_simulate_grid.py per period")
    args = p.parse_args()
    bat = Battery(**cfg["battery"])
    if args.periods:
        periods = parse_periods(args.periods)
    else:
        periods = mod.get("periods") or [{"start": grid["start"], "end": grid["end"]}]
    starts = [pd.Timestamp(q["start"]) for q in periods]
    ends = [pd.Timestamp(q["end"]) for q in periods]
    suffix = periods_suffix(periods)
    print("Training periods:", [f"{d:%Y-%m-%d}:{h:%Y-%m-%d}" for d, h in zip(starts, ends, strict=True)])
    proc = ROOT / cfg["data"]["processed_dir"]
    folder = ROOT / "reports" / "model"
    folder.mkdir(parents=True, exist_ok=True)

    panel = pd.concat([pd.read_parquet(proc / f"panel_bess_{d:%Y%m%d}_{h:%Y%m%d}.parquet")
                       for d, h in zip(starts, ends, strict=True)], ignore_index=True)
    panel["day"] = pd.to_datetime(panel["day"]).dt.date
    fundamentals = list(mod["fundamentals"])
    t = learning_table(panel, pd.read_parquet(proc / "fundamentals.parquet"),
                       pd.read_parquet(proc / "fuels.parquet"), fundamentals)
    cols = z_columns(t)
    print(f"Table: {len(t)} rows ({t['day'].nunique()} days x {t['gw'].nunique()} powers), "
          f"{len(cols)} z variables; y defined on {t['y'].notna().mean():.1%} of the rows")
    print(f"  y: median {t['y'].median():.3f}, 99th percentile {t['y'].quantile(0.99):.1f}, "
          f"min {t['y'].min():.0f}, max {t['y'].max():.0f}")
    missing = t[cols].isna().mean()
    if missing.max() > 0:
        print(f"  variables with gaps: {missing[missing > 0].round(4).to_dict()}")

    factories = {}
    if "delta" in args.targets:  # delta needs no weighting: its squared error already is the price error
        if "ridge" in args.models:
            factories["ridge_delta"] = lambda: RidgeDelta(cols, alpha=float(mod["alpha_ridge"]))
        if "gbm" in args.models:
            factories["gbm_delta"] = lambda: GBMDelta(cols, **mod["gbm"])
    for w in args.weightings if "ratio" in args.targets else []:
        if "ridge" in args.models:
            factories[f"ridge{SUFFIX[w]}"] = (
                lambda w=w: RidgeImpact(cols, alpha=float(mod["alpha_ridge"]), weighting=w))
        if "gbm" in args.models:
            factories[f"gbm{SUFFIX[w]}"] = (lambda w=w: GBMImpact(cols, weighting=w, **mod["gbm"]))
    names = list(factories)
    # in the figures, the weighted models if any (the others have errors of hundreds of €/MWh)
    in_figure = [n for n in names if n.endswith(("_p0sq", "_delta"))] or names

    t0 = time.perf_counter()
    preds = monthly_cv(t, factories)
    print(f"Monthly validation ({t['month'].nunique()} months): {time.perf_counter() - t0:.0f} s")
    preds["y_no_impact"] = 1.0

    met = error_metrics(t, preds, names + ["no_impact"])
    pg = by_gw(t, preds, names, bat.duration_hours)
    by_month = pd.concat([error_metrics(t.loc[idx], preds.loc[idx], names + ["no_impact"]).assign(month=m)
                          for m, idx in t.groupby("month").groups.items()], ignore_index=True)
    met.to_csv(folder / f"metrics_{suffix}.csv", index=False, float_format="%.4f")
    by_month.to_csv(folder / f"metrics_by_month_{suffix}.csv", index=False, float_format="%.4f")
    pg.to_csv(folder / f"by_gw_{suffix}.csv", index=False, float_format="%.3f")
    t[["timestamp_utc", "gw", "p0", "fleet_price", "y"]].join(preds).to_parquet(
        proc / f"cv_predictions_{suffix}.parquet", index=False)

    title = f"{t['day'].min():%d/%m/%Y}–{t['day'].max():%d/%m/%Y}"
    gw_figure(pg, ["simulated", *in_figure, "no_impact"], title, folder / f"model_gw_{suffix}.png")
    gws_fig = [g for g in (5.0, 17.0) if g in set(t["gw"])]
    hour_figure(t, preds, in_figure, gws_fig, title, folder / f"model_by_hour_{suffix}.png")

    # final models, on the whole period, for stage 3 (pce68.model.impact.adjust_forecast)
    final = {n: f().fit(t, t["gw"].to_numpy(), t["y"].to_numpy()) for n, f in factories.items()}
    for n, m in final.items():
        if n.startswith("ridge"):
            ridge_coefficients(m).to_csv(folder / f"coefficients_{n}_{suffix}.csv", index=False,
                                         float_format="%.5f")
    joblib.dump({"models": final, "columns": cols, "fundamentals": fundamentals, "period": suffix},
                proc / f"impact_model_{suffix}.joblib")

    pd.set_option("display.width", 220)
    print("\nOut-of-sample errors:")
    print(met.round(3).to_string(index=False))
    print("\nMean price error per test month (€/MWh):")
    print(by_month.pivot(index="month", columns="model", values="mae_price_eur_mwh").round(1).to_string())
    print("\nPer power:")
    print(pg.pivot(index="gw", columns="source").round(1).to_string())
    print(f"\nSaved to {folder.relative_to(ROOT)}/ and {proc.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
