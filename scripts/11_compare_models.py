"""Compares the impact models (script 10) trained on different periods, on the same rows.

    uv run python scripts/11_compare_models.py     # parameters: config/base.yaml, section comparison

Retrains nothing: reads the out-of-sample predictions (data/processed/cv_predictions_<suffix>.parquet, one
per training) and the simulated panel of each period (data/processed/panel_bess_*.parquet, for the fleet's
schedule). Only the (quarter-hour, GW) rows present in ALL the trainings are compared: otherwise a model
trained on more months would be evaluated on more data and the comparison would not be fair.

Variants = training x model (gbm/ridge, delta/p0sq). References: "simulated" (the simulator, the truth being
imitated) and "no_impact" (p^X = p0, no batteries). Outputs in reports/model/comparison/ (texts in English,
like the deliverable):

    summary.csv      per variant: price errors, and spread and revenue error over the whole GW grid
    by_gw.csv        per GW: mean price, daily spread and revenue of each variant and of the references
    by_month.csv     mean price error per test month
    compare_gw.png   spread and revenue against the power
    compare_error_gw.png  the same as error against the simulator (differences are easier to see)
    compare_month.png     price error per month, one panel per model
    model_comparison.xlsx everything above in one Excel file
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from openpyxl import Workbook

from pce68.dispatch.battery import Battery
from pce68.excel import F_NOTE, F_TITLE, F_TXT
from pce68.excel import table as excel_table
from pce68.model.impact import by_gw

ROOT = Path(__file__).resolve().parents[1]
KEY = ["timestamp_utc", "gw"]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
LOW_P0_EUR_MWH = 5  # "p0 below 5" columns: prices near zero, where the ratio models struggle
# one colour and one marker per model (fixed order, validated palette: see the dataviz skill); the training
# is told apart by the line style (solid = the last one, more data; dotted = the first one)
MODELS = {
    "gbm_delta": ("#2a78d6", "o", "Gradient boosting, Δ target"),
    "gbm_p0sq": ("#eb6834", "s", "Gradient boosting, ratio (p0² weights)"),
    "ridge_delta": ("#1baf7a", "^", "Ridge, Δ target"),
    "ridge_p0sq": ("#eda100", "D", "Ridge, ratio (p0² weights)"),
}
LINE_STYLES = [":", "-", "--", "-."]


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def load(cfg: dict) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Common rows (t) and, per training, its predictions aligned with t."""
    proc = ROOT / cfg["data"]["processed_dir"]
    panel = pd.concat([pd.read_parquet(f) for f in sorted(proc.glob("panel_bess_*.parquet"))])
    panel = panel[panel["analysed"]].drop_duplicates(KEY)
    panel["day"] = pd.to_datetime(panel["day"]).dt.date
    raw = {}
    for e in cfg["comparison"]["trainings"]:
        d = pd.read_parquet(proc / f"cv_predictions_{e['suffix']}.parquet")
        raw[e["name"]] = d.drop_duplicates(KEY)
    common = None
    for d in raw.values():
        k = pd.MultiIndex.from_frame(d[KEY])
        common = k if common is None else common.intersection(k)
    t = (pd.DataFrame(index=common).reset_index()
         .merge(panel[[*KEY, "day", "resolution_min", "fleet_mw", "fleet_price"]], on=KEY, how="left")
         .merge(next(iter(raw.values()))[[*KEY, "p0"]], on=KEY, how="left")
         .sort_values(KEY).reset_index(drop=True))
    t["month"] = pd.to_datetime(t["day"]).dt.strftime("%Y-%m")
    preds = {n: t[KEY].merge(d, on=KEY, how="left") for n, d in raw.items()}
    return t, preds


def compute(t: pd.DataFrame, preds: dict[str, pd.DataFrame], models: list[str], hours: float):
    """summary, by_gw and by_month of every variant."""
    columns = {f"{n} | {m}": preds[n][f"p_{m}"] for n in preds for m in models}
    p = pd.DataFrame(columns)
    p["no_impact"] = t["p0"]
    pg = by_gw(t, p.rename(columns=lambda c: f"p_{c}"), list(columns), hours)
    spread_col = [c for c in pg.columns if c.startswith("spread_")][0]
    pg = pg.rename(columns={spread_col: "daily_spread_eur_mwh", "mean_price": "mean_price_eur_mwh",
                            "revenue_eur_mw_day": "revenue_eur_mw_day"})
    pg["training"] = pg["source"].str.split(" \\| ").str[0].where(pg["source"].str.contains("\\|"), "-")
    pg["model"] = pg["source"].str.split(" \\| ").str[-1]
    pg = pg[["gw", "training", "model", "mean_price_eur_mwh", "daily_spread_eur_mwh", "revenue_eur_mw_day"]]

    sim = pg[pg["model"] == "simulated"].set_index("gw")
    gmax = pg["gw"].max()
    rows = []
    for variant in [*columns, "no_impact"]:
        train, m = (variant.split(" | ") if " | " in variant else ("-", variant))
        price = t["p0"] if m == "no_impact" else p[variant]
        e = (price - t["fleet_price"]).to_numpy(float)
        low = (t["p0"].abs() < LOW_P0_EUR_MWH).to_numpy()
        x = pg[(pg["training"] == train) & (pg["model"] == m)].set_index("gw")
        sp, rev = "daily_spread_eur_mwh", "revenue_eur_mw_day"
        rel_sp = float((100 * (x[sp] - sim[sp]).abs() / sim[sp]).mean())
        rel_rev = float((100 * (x[rev] - sim[rev]).abs() / sim[rev]).mean())
        rows.append({
            "training": train, "model": m, "rows": len(t),
            "price_MAE_eur_mwh": np.abs(e).mean(), "price_RMSE_eur_mwh": np.sqrt((e**2).mean()),
            "price_MAE_p0_below_5": np.abs(e[low]).mean(), "price_MAE_p0_above_5": np.abs(e[~low]).mean(),
            "spread_error_pct_mean_over_GW": rel_sp,
            "revenue_error_pct_mean_over_GW": rel_rev,
            f"spread_error_{gmax:g}GW_eur_mwh": x.loc[gmax, sp] - sim.loc[gmax, sp],
            f"revenue_error_{gmax:g}GW_eur_mw_day": x.loc[gmax, rev] - sim.loc[gmax, rev],
        })
    summary = pd.DataFrame(rows).sort_values("price_MAE_eur_mwh").reset_index(drop=True)

    months = []
    for variant in [*columns, "no_impact"]:
        train, m = (variant.split(" | ") if " | " in variant else ("-", variant))
        price = t["p0"] if m == "no_impact" else p[variant]
        err = (price - t["fleet_price"]).abs().groupby(t["month"]).mean()
        err = err.rename_axis("month").reset_index(name="price_MAE_eur_mwh")
        months.append(err.assign(training=train, model=m))
    return summary, pg, pd.concat(months, ignore_index=True)


def gw_figure(pg: pd.DataFrame, trainings: list[str], models: list[str], out: Path, error: bool,
              title: str) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.8))
    sim = pg[pg["model"] == "simulated"].set_index("gw")
    for ax, col, name in ((axes[0], "daily_spread_eur_mwh", "Daily 2 h spread (€/MWh)"),
                          (axes[1], "revenue_eur_mw_day", "Fleet revenue (€/MW/day)")):
        def series(df, col=col):
            s = df.set_index("gw")[col]
            return s - sim[col] if error else s

        if error:
            ax.axhline(0, color=INK, linewidth=1.6, label="Simulator (reference)")
        else:
            ax.plot(sim.index, sim[col], color=INK, linewidth=2.4, label="Simulator (reference)")
        ni = series(pg[pg["model"] == "no_impact"])
        if error:  # its error (tens of €) crushes the scale: it is given in a note
            note = f"No impact (off scale), at {ni.index.max():g} GW: {ni.iloc[-1]:+.0f}"
            ax.text(0.02, 0.96, note, transform=ax.transAxes, fontsize=8, color=INK_2, va="top")
        else:
            ax.plot(ni.index, ni.values, color=GREY, linestyle="--", linewidth=1.6,
                    label="No impact (p = p0)")
        for m, (colour, marker, label) in MODELS.items():
            if m not in models:
                continue
            for k, n in enumerate(trainings):
                s = series(pg[(pg["training"] == n) & (pg["model"] == m)])
                ax.plot(s.index, s.values, color=colour, marker=marker, markersize=5, linewidth=1.8,
                        linestyle=LINE_STYLES[k % len(LINE_STYLES)], label=f"{label}, trained on {n}")
        suffix = " — error vs simulator" if error else ""
        ax.set_title(name + suffix, loc="left", fontsize=11, color=INK)
        ax.set_xlabel("Installed battery power in Spain (GW)", fontsize=9, color=INK_2)
        style(ax)
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=2, frameon=False, fontsize=8)
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout(rect=(0, 0.19, 1, 0.95))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def month_figure(months: pd.DataFrame, trainings: list[str], models: list[str], out: Path,
                 title: str) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7), sharex=True, sharey=True)
    ni = months[months["model"] == "no_impact"].set_index("month")["price_MAE_eur_mwh"]
    for ax, m in zip(axes.ravel(), models, strict=False):
        colour, marker, label = MODELS[m]
        ax.plot(ni.index, ni.values, color=GREY, linestyle="--", linewidth=1.6, label="No impact (p = p0)")
        for k, n in enumerate(trainings):
            sel = (months["training"] == n) & (months["model"] == m)
            s = months[sel].set_index("month")["price_MAE_eur_mwh"]
            ax.plot(s.index, s.values, color=colour, marker=marker, markersize=5, linewidth=1.8,
                    linestyle=LINE_STYLES[k % len(LINE_STYLES)], label=f"trained on {n}")
        ax.set_title(label, loc="left", fontsize=10, color=INK)
        ax.legend(frameon=False, fontsize=8)
        ax.tick_params(axis="x", rotation=45)
        style(ax)
    for ax in axes[:, 0]:
        ax.set_ylabel("Mean absolute price error (€/MWh)", fontsize=9, color=INK_2)
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def export_excel(summary, pg, months, note: list[str], out: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["A1"].font = "Model comparison on identical rows", F_TITLE
    for i, txt in enumerate(note):
        ws.cell(row=2 + i, column=1, value=txt).font = F_NOTE
    row = 3 + len(note)
    fmt = {c: "0.00" for c in summary.columns if c not in ("training", "model", "rows")}
    fmt["rows"] = "#,##0"
    excel_table(ws, row, summary, fmt)
    for name, df in (("By GW", pg), ("By month", months)):
        w = wb.create_sheet(name)
        w.sheet_view.showGridLines = False
        excel_table(w, 1, df, {c: "0.00" for c in df.columns if df[c].dtype.kind == "f"})
    ws2 = wb.create_sheet("Read me")
    ws2.sheet_view.showGridLines = False
    for i, txt in enumerate(["How to read this workbook", "",
                             "Summary: one row per variant (training period x model), sorted by price MAE.",
                             "By GW: price, daily spread and fleet revenue for each battery power.",
                             "By month: mean absolute price error per test month.", "", *note]):
        ws2.cell(row=1 + i, column=1, value=txt).font = F_TITLE if i == 0 else F_TXT
    ws2.column_dimensions["A"].width = 110
    wb.save(out)


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    com = cfg["comparison"]
    models = list(com["models"])
    trainings = [e["name"] for e in com["trainings"]]
    hours = Battery(**cfg["battery"]).duration_hours
    folder = ROOT / "reports" / "model" / "comparison"
    folder.mkdir(parents=True, exist_ok=True)

    t, preds = load(cfg)
    missing = t[["fleet_price", "fleet_mw", "p0"]].isna().any(axis=1).sum()
    if missing:
        raise SystemExit(f"{missing} common rows without panel or p0: some panel_bess_*.parquet is missing")
    period = f"{t['day'].min():%d/%m/%Y}–{t['day'].max():%d/%m/%Y}"
    summary, pg, months = compute(t, preds, models, hours)
    summary.to_csv(folder / "summary.csv", index=False, float_format="%.3f")
    pg.to_csv(folder / "by_gw.csv", index=False, float_format="%.3f")
    months.to_csv(folder / "by_month.csv", index=False, float_format="%.3f")

    title = f"Same rows for every model: {period}, {t['day'].nunique()} days, {len(t):,} quarter-hours"
    gw_figure(pg, trainings, models, folder / "compare_gw.png", False, "Models vs simulator. " + title)
    gw_figure(pg, trainings, models, folder / "compare_error_gw.png", True, "Error vs simulator. " + title)
    month_figure(months, trainings, models, folder / "compare_month.png", "Price error by month. " + title)
    note = [f"Evaluated on the {len(t):,} (quarter-hour, GW) rows common to all training sets: {period}.",
            "Out-of-sample: each month is predicted by a model trained without that month.",
            "Errors are against the simulator (the LP fleet on OMIE curves), not against the real market.",
            "Revenue values the simulated fleet schedule at each set of prices."]
    export_excel(summary, pg, months, note, folder / "model_comparison.xlsx")

    pd.set_option("display.width", 220)
    print(f"{len(t):,} common rows, {period}, trainings: {', '.join(trainings)}\n")
    print(summary.round(2).to_string(index=False))
    print(f"\nSaved to {folder.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
