"""Stage 3 of the BESS-cannibalization document: adjusts ENGIE's forecast with the impact model.

    uv run python scripts/12_adjust_forecast.py                    # parameters: config/base.yaml, forecast
    uv run python scripts/12_adjust_forecast.py --case base_case   # one case of config forecast.cases

Cross-check of the reference chain (scripts/14_lp_forecast.py). Reads the forecast case (hourly, 2027-2040),
turns it into quarter-hours, applies the models of scripts/10_impact_model.py
(data/processed/impact_model_<suffix>.joblib) with the constant battery powers X of config forecast.gw and
goes back to hours. Column mapping and assumptions: header of pce68.model.forecast.

CONFIDENTIAL ENGIE DATA: everything is written to data/processed/forecast_adjusted/<case>/ (ignored by git),
never to reports/. Outputs (texts in English):

    forecast_adjusted.parquet  one row per hour: p_engie and the adjusted price of each model and GW
    annual_summary.csv         per year, model and GW: mean price, daily 2 h spread, hours with price <= 0
    coverage.csv               per year: % of hours outside the range seen in training (per variable)
    forecast_adjusted.xlsx     summary and coverage in Excel
    adjusted_spread.png        spread per year before and after, and coverage of the training domain
    adjusted_profile.png       mean price by hour of the day, before and after, in two years
"""

from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from openpyxl import Workbook

from pce68.dispatch.battery import Battery
from pce68.excel import F_NOTE, F_TITLE
from pce68.excel import table as excel_table
from pce68.features.metrics import daily_spread
from pce68.model.forecast import (
    REAL_VARIABLES,
    TZ,
    coverage,
    fixed_assumptions,
    read_forecast,
    select_case,
    to_hours,
    to_quarter_hours,
    training_reference,
)
from pce68.model.impact import adjust_forecast
from pce68.units import gw_label

ROOT = Path(__file__).resolve().parents[1]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
COLOUR = {"gbm_delta": "#2a78d6", "gbm_p0sq": "#eb6834", "ridge_delta": "#1baf7a"}
NAME = {"gbm_delta": "Gradient boosting, Δ target", "gbm_p0sq": "Gradient boosting, ratio (p0² weights)",
        "ridge_delta": "Ridge, Δ target"}
# sequential blue ramp (light -> dark) to order the powers
RAMP = ["#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95",
        "#104281", "#0d366b"]
PROFILE_YEARS = [2028, 2035]


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def yearly_spread(ts: pd.Series, price: pd.Series, hours: float) -> pd.Series:
    """Mean daily spread of each local year (hourly prices)."""
    d = daily_spread(pd.DataFrame({"timestamp_utc": ts, "price_es": price.to_numpy(),
                                   "resolution_min": 60}), hours)
    col = d.columns[1]
    year = pd.to_datetime(d["local_day"]).dt.year
    return d.groupby(year)[col].mean()


def colours(n: int) -> list[str]:
    """n colours of the blue ramp, light -> dark, evenly spread."""
    if n == 1:
        return [RAMP[-3]]
    return [RAMP[i] for i in np.linspace(0, len(RAMP) - 1, n).round().astype(int)]


def spread_figure(res: pd.DataFrame, cov: pd.DataFrame, gws: list[str], out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4), gridspec_kw={"width_ratios": [1.5, 1]})
    ax = axes[0]
    base = res[(res["model"] == "gbm_delta") & (res["gw"] == gws[0])].set_index("year")
    ax.plot(base.index, base["spread_E"], color=INK, linewidth=2.4, label="ENGIE forecast (no extra BESS)")
    for g, c in zip(gws, colours(len(gws)), strict=True):
        s = res[(res["model"] == "gbm_delta") & (res["gw"] == g)].set_index("year")
        ax.plot(s.index, s["spread_adj"], color=c, marker="o", markersize=3,
                linewidth=1.6, label=f"Adjusted, {g} GW (gradient boosting, Δ target)")
    ax.set_title("Mean daily 2 h spread (€/MWh)", loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=7, ncol=2)
    style(ax)
    ax = axes[1]
    ax.bar(cov.index - 0.2, cov["all_in_range_pct"], color="#898781", width=0.4,
           label="All inputs inside the training range")
    ax.bar(cov.index + 0.2, cov["all_in_range_excl_ccgt_pct"], color="#c9c8c2", width=0.4,
           label="Same, ignoring gas (CCGT)")
    ax.set_ylim(0, 100)
    ax.set_title("Hours inside the training range (%)", loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    style(ax)
    for a in axes:
        a.set_xlabel("Year", fontsize=9, color=INK_2)
    fig.suptitle("Effect of BESS on the ENGIE base-case forecast, and how far it is from the training data",
                 x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def profile_figure(hourly: pd.DataFrame, models: list[str], gw: str, years: list[int], out: Path) -> None:
    fig, axes = plt.subplots(1, len(years), figsize=(5.6 * len(years), 4.4), sharey=True)
    hour = hourly["timestamp_utc"].dt.tz_convert(TZ)
    for ax, a in zip(np.atleast_1d(axes), years, strict=True):
        m = (hour.dt.year == a).to_numpy()
        ax.plot(range(24), hourly.loc[m, "p_engie"].groupby(hour[m].dt.hour).mean(), color=INK,
                linewidth=2.4, label="ENGIE forecast")
        for mod in models:
            s = hourly.loc[m, f"{mod}_{gw}GW"].groupby(hour[m].dt.hour).mean()
            ax.plot(range(24), s, color=COLOUR[mod], linewidth=1.8, label=f"{NAME[mod]}, {gw} GW")
        ax.set_title(str(a), loc="left", fontsize=11, color=INK)
        ax.set_xticks(range(0, 24, 3))
        ax.set_xlabel("Hour of day (local time)", fontsize=9, color=INK_2)
        style(ax)
    np.atleast_1d(axes)[0].set_ylabel("Mean day-ahead price (€/MWh)", fontsize=9, color=INK_2)
    np.atleast_1d(axes)[0].legend(frameon=False, fontsize=8)
    fig.suptitle(f"Mean price by hour: ENGIE forecast vs adjusted for {gw} GW of BESS", x=0.01, ha="left",
                 fontsize=12, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    fc = cfg["forecast"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", help="forecast case of config forecast.cases (default: the first one)")
    args = ap.parse_args()
    case = select_case(fc, args.case)
    proc = ROOT / cfg["data"]["processed_dir"]
    out = ROOT / fc["output"] / case["name"]
    out.mkdir(parents=True, exist_ok=True)
    battery_hours = Battery(**cfg["battery"]).duration_hours
    gws, models = [float(g) for g in fc["gw"]], list(fc["models"])
    labels = [gw_label(g) for g in gws]

    package = joblib.load(proc / f"impact_model_{fc['training']}.joblib")
    fundamentals = package["fundamentals"]
    start = pd.Timestamp(fc["training"][:8], tz="UTC")
    ref = training_reference(proc, start)

    # inputs the forecast does not have: constant value (config) or training median
    gas, co2, pumping = fixed_assumptions(proc, start, fc["assumptions"])
    print(f"Fixed assumptions (not in the forecast): gas {gas:.1f} €/MWh, CO2 {co2:.1f} €/t, "
          f"pumping consumption {pumping:.0f} MW")

    raw, warnings = read_forecast(ROOT / case["file"])
    for w in warnings:
        print("  repaired value:", w)
    q = to_quarter_hours(raw, gas, co2, pumping)
    print(f"Forecast: {len(raw):,} hours ({raw['FechaLocal'].min():%d/%m/%Y}-"
          f"{raw['FechaLocal'].max():%d/%m/%Y}) -> {len(q):,} quarter-hours")

    # check of the chain: without batteries the ridge delta must not change the price
    r0 = adjust_forecast(package["models"]["ridge_delta"], q, 0.0, fundamentals)
    print(f"Check (ridge delta, 0 GW): largest difference with the forecast = "
          f"{(r0['p_adjusted'] - r0['p_engie']).abs().max():.2e} €/MWh")

    hourly = to_hours(q.assign(p_engie=q["p_engie"]), ["p_engie"])
    for mod in models:
        for g, lab in zip(gws, labels, strict=True):
            r = adjust_forecast(package["models"][mod], q, g, fundamentals)
            h = to_hours(r, ["p_adjusted"]).rename(columns={"p_adjusted": f"{mod}_{lab}GW"})
            hourly = hourly.merge(h, on="timestamp_utc", how="left")
            print(f"  {mod} {lab} GW: mean price {h.iloc[:, 1].mean():.1f} "
                  f"(forecast {hourly['p_engie'].mean():.1f})")
    hourly.to_parquet(out / "forecast_adjusted.parquet", index=False)

    # summary per year
    year = hourly["timestamp_utc"].dt.tz_convert(TZ).dt.year
    sp0 = yearly_spread(hourly["timestamp_utc"], hourly["p_engie"], battery_hours)
    rows = []
    for mod in models:
        for lab in labels:
            p = hourly[f"{mod}_{lab}GW"]
            sp = yearly_spread(hourly["timestamp_utc"], p, battery_hours)
            for a in sorted(year.unique()):
                m = (year == a).to_numpy()
                rows.append({
                    "year": a, "model": mod, "gw": lab, "price_E": hourly.loc[m, "p_engie"].mean(),
                    "price_adj": p[m].mean(), "spread_E": sp0[a], "spread_adj": sp[a],
                    "hours_le_0_E_pct": 100 * (hourly.loc[m, "p_engie"] <= 0).mean(),
                    "hours_le_0_adj_pct": 100 * (p[m] <= 0).mean()})
    res = pd.DataFrame(rows)
    res["price_change_pct"] = 100 * (res["price_adj"] / res["price_E"] - 1)
    res["spread_change_pct"] = 100 * (res["spread_adj"] / res["spread_E"] - 1)
    cov = coverage(to_hours(q, REAL_VARIABLES), ref)
    cov_cols = ["all_in_range_pct", "all_in_range_excl_ccgt_pct"]
    res = res.merge(cov[cov_cols].reset_index(), on="year", how="left")
    res.insert(0, "case", case["name"])
    res.to_csv(out / "annual_summary.csv", index=False, float_format="%.2f")
    cov.to_csv(out / "coverage.csv", float_format="%.1f")

    spread_figure(res, cov, labels, out / "adjusted_spread.png")
    years = [a for a in PROFILE_YEARS if a in set(year)] or sorted(set(year))[:1]
    profile_figure(hourly, models, labels[-1], years, out / "adjusted_profile.png")
    note = ["Written for ENGIE internal use: derived from the confidential ENGIE forecast.",
            f"Forecast case: {case['name']} ({case['file']}). {fc['baseline_assumption']}",
            "Cross-check of the reference chain (scripts/14_lp_forecast.py, LP + price response).",
            f"Fixed inputs the forecast does not contain: gas {gas:.1f} €/MWh, CO2 {co2:.1f} €/t, "
            f"pumping consumption {pumping:.0f} MW (training medians).",
            "Constant installed BESS power per scenario; the model was trained on 1-17 GW.",
            "Outside the training range the models extrapolate flat (trees) or linearly (ridge): "
            "see Coverage."]
    wb = Workbook()
    for name, df, fmt in (("Summary", res, "0.0"), ("Coverage", cov.reset_index(), "0.0")):
        ws = wb.active if name == "Summary" else wb.create_sheet(name)
        ws.title = name
        ws.sheet_view.showGridLines = False
        ws["A1"], ws["A1"].font = f"ENGIE forecast adjusted for BESS: {name}", F_TITLE
        for i, t in enumerate(note):
            ws.cell(row=2 + i, column=1, value=t).font = F_NOTE
        excel_table(ws, 3 + len(note), df, {c: fmt for c in df.columns if df[c].dtype.kind == "f"})
    wb.save(out / "forecast_adjusted.xlsx")

    pd.set_option("display.width", 220)
    print("\nCoverage of the training domain (% of hours outside the range seen):")
    print(cov.to_string())
    view = res[(res["model"] == models[0]) & (res["gw"] == labels[-1])]
    print(f"\n{models[0]}, {labels[-1]} GW:")
    print(view[["year", "price_E", "price_adj", "price_change_pct", "spread_E", "spread_adj",
                "spread_change_pct", "all_in_range_excl_ccgt_pct"]].round(1).to_string(index=False))
    print(f"\nSaved to {out.relative_to(ROOT)}/ (ignored by git)")


if __name__ == "__main__":
    main()
