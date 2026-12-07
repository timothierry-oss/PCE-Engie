"""Simulates battery fleets on a day's OMIE curves and compares before/after.

    uv run python scripts/05_simulate_batteries.py                      # day and scenarios from the config
    uv run python scripts/05_simulate_batteries.py --day 2025-05-15 --gw 0 5 17 --step-mw 0

For each scenario (GW installed) it adds charging as demand and discharging as supply
(pce68.dispatch.fleet), recomputes the price of each period and stores in reports/simulation/:

    prices_YYYYMMDD.csv      price and fleet power per period and scenario
    summary_YYYYMMDD.csv     2 h spread and revenue per MW of each scenario
    profile_YYYYMMDD.png     price of the day and fleet charging/discharging
    curves_YYYYMMDD.png      supply and demand curves before/after in one charging hour and one
                             discharging hour
    summary_YYYYMMDD.png     spread and revenue per MW against the fleet size
    simulation_YYYYMMDD.xlsx the same tables with native Excel charts

They are OUTPUTS: fully regenerated every time and never edited by hand (to work in Excel, make a copy).
Their texts are in English, like the deliverable. The assumptions are in pce68.dispatch.fleet.

With --from-csv nothing is simulated: Excel and charts are rebuilt from the stored CSV files.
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
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference, ScatterChart, Series

from pce68.data.curves import PRICE_MAX, PRICE_MIN, local_file, parse_curves
from pce68.dispatch.battery import Battery
from pce68.dispatch.fleet import cycle, dispatch
from pce68.excel import F_NOTE, F_TITLE, F_TXT
from pce68.excel import table as excel_table
from pce68.features.metrics import daily_spread

ROOT = Path(__file__).resolve().parents[1]
TZ = "Europe/Madrid"

# Ink and ordinal blue ramp (darker = more GW); the no-battery reference in grey.
INK, INK_2, MUTED, GRIDLINE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
BLUES = ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]
ORANGE = "#eb6834"


def load_curves(day: date) -> pd.DataFrame:
    raw = local_file(ROOT / "data" / "raw" / "curva_pbc", day)
    processed = ROOT / "data" / "processed" / "curves" / f"curves_{day:%Y%m%d}.parquet"
    if raw is not None:
        return parse_curves(raw.read_bytes().decode("latin-1"))
    if processed.exists():
        return pd.read_parquet(processed)
    raise SystemExit(f"No curves for {day}: download them with scripts/02_download_curves.py")


def colours(gws: list[float]) -> dict[float, str]:
    with_fleet = [g for g in gws if g > 0]
    step = (len(BLUES) - 1) / max(len(with_fleet) - 1, 1)
    return {0: MUTED} | {g: BLUES[round(i * step)] for i, g in enumerate(with_fleet)}


def label(gw: float) -> str:
    return "no batteries" if gw == 0 else f"{gw:g} GW"


def style(ax) -> None:
    ax.grid(True, color=GRIDLINE, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#c3c2b7")
    ax.tick_params(colors=INK_2, labelsize=9)


def steps(g: pd.DataFrame, side: str, extra_mw: float) -> tuple[np.ndarray, np.ndarray]:
    """Cumulative curve (MW, €/MWh) of a period; `extra_mw` = battery block, always matched."""
    s = g[g["side"] == side]
    p = s["price"].to_numpy(float)
    q = s["mw"].to_numpy(float)
    # matched flows and the battery go to the price extremes, as in curves.prices
    if side == "supply":
        p = np.where(s["bid_type"].str.startswith("Imp"), PRICE_MIN, p)
        p, q = np.append(p, PRICE_MIN), np.append(q, extra_mw)
        order = np.argsort(p, kind="stable")
    else:
        p = np.where(s["bid_type"].str.startswith("Exp"), PRICE_MAX, p)
        p, q = np.append(p, PRICE_MAX), np.append(q, extra_mw)
        order = np.argsort(-p, kind="stable")
    return np.concatenate([[0.0], np.cumsum(q[order])]), np.concatenate([[p[order][0]], p[order]])


def profile_figure(table: pd.DataFrame, gws, col, day, out: Path) -> None:
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(10, 7.5), sharex=True, height_ratios=[3, 2])
    x = table["hour"].to_numpy()
    for gw in gws:
        ls, lw = ("--", 1.6) if gw == 0 else ("-", 2)
        ax.step(x, table[f"price_{gw:g}gw"], where="post", color=col[gw], ls=ls, lw=lw, label=label(gw))
        if gw > 0:
            ax2.step(x, table[f"mw_{gw:g}gw"] / 1000, where="post", color=col[gw], lw=2, label=label(gw))
    ax.set_title(f"Spanish day-ahead price, {day:%d/%m/%Y}: before and after batteries",
                 loc="left", color=INK, fontsize=12)
    ax.set_ylabel("€/MWh", color=INK_2)
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(0.42, 0.85), labelcolor=INK_2)
    for gw in gws:  # direct label at the end of each line
        ax.annotate(label(gw), xy=(x[-1], table[f"price_{gw:g}gw"].iloc[-1]), xytext=(4, 0),
                    textcoords="offset points", va="center", fontsize=8, color=INK_2)
    ax2.axhline(0, color="#c3c2b7", lw=1)
    ax2.set_ylabel("GW on the grid", color=INK_2)
    ax2.set_title("Battery fleet: charging (+, extra demand) and discharging (−, extra supply)",
                  loc="left", color=INK_2, fontsize=10)
    ax2.set_xlabel("local hour (start of period)", color=INK_2)
    ax2.set_xticks(range(0, 25, 2))
    for a in (ax, ax2):
        style(a)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def curves_figure(curves: pd.DataFrame, table: pd.DataFrame, gw: float, col, day, out: Path) -> None:
    delta = table[f"mw_{gw:g}gw"]
    hours = [("charge", int(delta.idxmax())), ("discharge", int(delta.idxmin()))]
    fig, axs = plt.subplots(1, 2, figsize=(12, 5.2))
    for ax, (what, i) in zip(axs, hours, strict=True):
        row = table.loc[i]
        g = curves[curves["timestamp_utc"] == row["timestamp_utc"]]
        g = g[~g["bid_type"].str.fullmatch(r"C\d+") | g["matched"]]  # as curves.prices by default
        charge, discharge = max(row[f"mw_{gw:g}gw"], 0.0), max(-row[f"mw_{gw:g}gw"], 0.0)
        cuts = []
        for name, extra_d, extra_s, colour, ls in (
            (label(0), 0.0, 0.0, MUTED, "--"),
            (label(gw), charge, discharge, col[gw], "-"),
        ):
            qs, ps = steps(g, "supply", extra_s)
            qd, pdm = steps(g, "demand", extra_d)
            ax.step(qs / 1000, ps, where="pre", color=colour, ls=ls, lw=2, label=f"supply, {name}")
            ax.step(qd / 1000, pdm, where="pre", color=colour, ls=ls, lw=1.2, alpha=0.8,
                    label=f"demand, {name}")
            cuts.append(qd[-1] / 1000)
        p0, p1 = round(row["price_0gw"], 1) + 0.0, round(row[f"price_{gw:g}gw"], 1) + 0.0  # no "-0.0"
        ax.axhline(p0, color=MUTED, lw=0.8, ls=":")
        ax.axhline(p1, color=col[gw], lw=0.8, ls=":")
        ax.annotate(f"{p0:.1f} → {p1:.1f} €/MWh", xy=(0.02, 0.95), xycoords="axes fraction",
                    color=INK, fontsize=10, va="top")
        mw = charge if what == "charge" else discharge
        ax.set_title(f"{row['hour_label']}: the fleet {'charges' if what == 'charge' else 'discharges'} "
                     f"{mw / 1000:.1f} GW", loc="left", color=INK, fontsize=11)
        ax.set_ylim(-60, max(150, p0, p1) * 1.3)
        ax.set_xlim(0, max(cuts) * 1.05)
        ax.set_xlabel("cumulative power (GW)", color=INK_2)
        ax.set_ylabel("€/MWh", color=INK_2)
        style(ax)
    axs[0].legend(frameon=False, fontsize=8, loc="center left", bbox_to_anchor=(0.02, 0.6),
                  labelcolor=INK_2)
    fig.suptitle(f"OMIE aggregate curves, {day:%d/%m/%Y} (complex bids: accepted volume; prices at −500 and "
                 f"{PRICE_MAX:g} €/MWh off the axis)", x=0.01, ha="left", color=INK_2, fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def summary_figure(summary: pd.DataFrame, day, out: Path) -> None:
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(11, 4.2))
    x = summary["gw"]
    ax.plot(x, summary["spread_2h"], color=BLUES[2], lw=2, marker="o", ms=8)
    ax.set_title("Daily 2 h spread (€/MWh)", loc="left", color=INK, fontsize=11)
    ax2.plot(x, summary["revenue_eur_mw"], color=BLUES[2], lw=2, marker="o", ms=8,
             label="fleet that moves the price")
    ax2.axhline(summary["price_taker_revenue_eur_mw"].iloc[0], color=ORANGE, lw=1.6, ls="--",
                label="1 MW price-taker (ceiling)")
    ax2.set_title("Daily revenue per installed MW (€/MW)", loc="left", color=INK, fontsize=11)
    ax2.legend(frameon=False, fontsize=9, labelcolor=INK_2)
    for a in (ax, ax2):
        a.set_xlabel("GW of batteries", color=INK_2)
        a.set_xticks(x)
        a.set_ylim(bottom=min(0, a.get_ylim()[0]))
        style(a)
    fig.suptitle(f"{day:%d/%m/%Y}", x=0.01, ha="left", color=INK_2, fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def _line(series, colour: str, width_pt: float = 2.0, dashed: bool = False) -> None:
    series.graphicalProperties.line.solidFill = colour.lstrip("#")
    series.graphicalProperties.line.width = int(width_pt * 12700)  # EMU
    series.smooth = False
    if dashed:
        series.graphicalProperties.line.dashStyle = "dash"


def export_excel(table: pd.DataFrame, summary: pd.DataFrame, gws, day, params: dict, out: Path) -> None:
    """Workbook with the simulation results and native Excel charts."""
    col = colours(gws)
    eur = "#,##0.00"
    wb = Workbook()

    ws = wb.active
    ws.title = "Read me"
    ws.sheet_view.showGridLines = False
    ws["A1"] = f"Battery fleet simulation on the OMIE curves, {day:%d/%m/%Y}"
    ws["A1"].font = F_TITLE
    texts = [
        "Generated by scripts/05_simulate_batteries.py. This file is an OUTPUT: it is fully regenerated",
        "every time the script runs. Save a copy under another name to work on it by hand.",
        "",
        "Sheets:",
        "  Prices     price of every hour in every scenario (€/MWh)",
        "  Fleet      fleet power on the grid: + charging (extra demand), − discharging (extra supply)",
        "  Summary    2 h spread and daily revenue per installed MW against GW installed",
        "",
        "Parameters:",
        *[f"  {k}: {v}" for k, v in params.items()],
        "",
        "Main assumptions (details in src/pce68/dispatch/fleet.py):",
        "  perfect foresight, at most one cycle per day, fixed interconnection flows,",
        "  other bids (pumped hydro, hydro, solar) do not react to the batteries.",
    ]
    for i, t in enumerate(texts):
        ws.cell(row=3 + i, column=1, value=t).font = F_TXT if t else F_NOTE
    ws.column_dimensions["A"].width = 100

    def hourly_sheet(name: str, title: str, note: str, prefix: str, scale: float, fmt: str,
                     y_axis: str, with_ref: bool):
        ws = wb.create_sheet(name)
        ws.sheet_view.showGridLines = False
        ws["A1"], ws["A2"] = title, note
        ws["A1"].font, ws["A2"].font = F_TITLE, F_NOTE
        scenarios = [g for g in gws if with_ref or g > 0]
        df = pd.DataFrame({"Hour": table["hour_label"]})
        for g in scenarios:
            df[label(g)] = table[f"{prefix}_{g:g}gw"] / scale
        last = excel_table(ws, 4, df, {c: fmt for c in df.columns if c != "Hour"})
        ch = LineChart()
        ch.title, ch.height, ch.width = title, 10, 24
        ch.y_axis.title, ch.x_axis.title = y_axis, "local hour"
        ch.add_data(Reference(ws, min_col=2, max_col=len(df.columns), min_row=4, max_row=last),
                    titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
        for series, g in zip(ch.series, scenarios, strict=True):
            _line(series, col[g], 1.5 if g == 0 else 2.25, dashed=g == 0)
        ch.x_axis.delete = ch.y_axis.delete = False
        ws.add_chart(ch, "H4")

    hourly_sheet("Prices", "Spanish day-ahead price (€/MWh)",
                 "Dashed grey line: no batteries. Darker = more GW.",
                 "price", 1, eur, "€/MWh", with_ref=True)
    hourly_sheet("Fleet", "Battery fleet power on the grid (GW)",
                 "Positive = the fleet charges (extra demand); negative = it discharges (extra supply).",
                 "mw", 1000, "0.00", "GW", with_ref=False)

    ws = wb.create_sheet("Summary")
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["A2"] = "Cannibalisation: spread and revenue against GW installed", (
        "Ceiling = 1 MW that does not move the price (pce68.dispatch.battery). Revenue of a single day.")
    ws["A1"].font, ws["A2"].font = F_TITLE, F_NOTE
    df = pd.DataFrame({
        "GW installed": summary["gw"],
        "MW cycling": summary["active_mw"],
        "Mean price (€/MWh)": summary["mean_price"],
        "Min. price (€/MWh)": summary["min_price"],
        "Max. price (€/MWh)": summary["max_price"],
        "2 h spread (€/MWh)": summary["spread_2h"],
        "Revenue (€/MW·day)": summary["revenue_eur_mw"],
        "Price-taker ceiling (€/MW·day)": summary["price_taker_revenue_eur_mw"],
    })
    formats = {c: eur for c in df.columns if c != "MW cycling"} | {"MW cycling": "#,##0"}
    last = excel_table(ws, 4, df, formats)
    x = Reference(ws, min_col=1, min_row=5, max_row=last)
    for n, (columns, title, axis, anchor) in enumerate([
        ([6], "Daily 2 h spread (€/MWh)", "€/MWh", "J4"),
        ([7, 8], "Daily revenue per installed MW (€/MW)", "€/MW", "J24"),
    ]):
        ch = ScatterChart()
        ch.title, ch.height, ch.width, ch.style = title, 9, 18, 13
        ch.x_axis.title, ch.y_axis.title = "GW of batteries", axis
        for j, c in enumerate(columns):
            series = Series(Reference(ws, min_col=c, min_row=5, max_row=last), x, title=df.columns[c - 1])
            ceiling = n == 1 and j == 1
            _line(series, ORANGE if ceiling else BLUES[2], 1.75 if ceiling else 2.25, dashed=ceiling)
            series.marker.symbol = "none" if ceiling else "circle"
            if not ceiling:
                series.marker.size = 8
                series.marker.graphicalProperties.solidFill = BLUES[2].lstrip("#")
                series.marker.graphicalProperties.line.solidFill = BLUES[2].lstrip("#")
            ch.series.append(series)
        ch.x_axis.delete = ch.y_axis.delete = False
        if len(columns) == 1:
            ch.legend = None
        ws.add_chart(ch, anchor)

    wb.save(out)


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    sim = cfg["simulation"]
    p = argparse.ArgumentParser()
    p.add_argument("--day", type=date.fromisoformat, default=date.fromisoformat(str(sim["day"])))
    p.add_argument("--gw", type=float, nargs="+", default=sim["scenarios_gw"])
    p.add_argument("--step-mw", type=float, default=sim["step_mw"],
                   help="size of each fleet tranche; 0 = the whole fleet in the same hours")
    p.add_argument("--from-csv", action="store_true",
                   help="do not simulate: rebuild Excel and charts from the CSV files of reports/simulation")
    args = p.parse_args()
    bat = Battery(**cfg["battery"])
    gws = sorted(set([0.0] + [float(g) for g in args.gw]))
    day = args.day

    folder = ROOT / "reports" / "simulation"
    folder.mkdir(parents=True, exist_ok=True)
    suffix = f"{day:%Y%m%d}"
    curves = load_curves(day)
    if args.from_csv:
        table = pd.read_csv(folder / f"prices_{suffix}.csv", parse_dates=["timestamp_utc"])
        summary = pd.read_csv(folder / f"summary_{suffix}.csv")
        gws = sorted(summary["gw"].astype(float))
    else:
        table, summary = simulate(curves, gws, bat, args.step_mw)
        csv = folder / f"prices_{suffix}.csv"
        table.drop(columns=["hour"]).to_csv(csv, index=False, float_format="%.2f")
        summary.to_csv(folder / f"summary_{suffix}.csv", index=False, float_format="%.2f")
    local = table["timestamp_utc"].dt.tz_convert(TZ)
    table["hour"] = local.dt.hour + local.dt.minute / 60
    h = table["resolution_min"].to_numpy(float) / 60

    col = colours(gws)
    # the repeated last row closes the step of the last hour in the chart
    closing = table.iloc[[-1]].assign(hour=table["hour"].iloc[-1] + h[-1])
    profile = pd.concat([table, closing], ignore_index=True)
    profile_figure(profile, gws, col, day, folder / f"profile_{suffix}.png")
    if max(gws) > 0:
        curves_figure(curves, table, max(gws), col, day, folder / f"curves_{suffix}.png")
    summary_figure(summary, day, folder / f"summary_{suffix}.png")
    params = {
        "day": f"{day:%d/%m/%Y}",
        "scenarios (GW)": ", ".join(f"{g:g}" for g in gws),
        "fleet tranche (MW)": "whole fleet at once" if args.step_mw <= 0 else f"{args.step_mw:g}",
        "battery": f"{bat.duration_hours:g} h, round-trip efficiency {bat.round_trip_efficiency:g}",
    }
    export_excel(table, summary, gws, day, params, folder / f"simulation_{suffix}.xlsx")
    print(f"\nSaved to {folder.relative_to(ROOT)}/")


def simulate(curves: pd.DataFrame, gws, bat: Battery, step_mw: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Prices and fleet power per period, and summary per scenario."""
    table = None
    rows = []
    for gw in gws:
        mw = gw * 1000
        step = mw if step_mw <= 0 else step_mw
        r = dispatch(curves, mw, bat, step) if mw > 0 else dispatch(curves, 0, bat, 1)
        if table is None:
            table = r[["timestamp_utc", "resolution_min"]].copy()
        table[f"price_{gw:g}gw"] = r["price_eur_mwh"]
        table[f"mw_{gw:g}gw"] = r["delta_mw"]

        h = r["resolution_min"].to_numpy(float) / 60
        spread = daily_spread(r.rename(columns={"price_eur_mwh": "price_es"}), bat.duration_hours)
        revenue = float((-r["delta_mw"] * r["price_eur_mwh"] * h).sum() / mw) if mw > 0 else np.nan
        rows.append({
            "gw": gw,
            "active_mw": sum(r.attrs["active_mw"].values()),
            "mean_price": r["price_eur_mwh"].mean(),
            "min_price": r["price_eur_mwh"].min(),
            "max_price": r["price_eur_mwh"].max(),
            "spread_2h": spread.iloc[0, 1],
            "revenue_eur_mw": revenue,
        })
        print(f"{label(gw):>13s}: 2 h spread = {rows[-1]['spread_2h']:6.2f} €/MWh, "
              f"revenue = {revenue:7.2f} €/MW, MW cycling = {rows[-1]['active_mw']:,.0f}")

    ref_price = table["price_0gw"].to_numpy(float)
    h = table["resolution_min"].to_numpy(float) / 60
    summary = pd.DataFrame(rows)
    summary["price_taker_revenue_eur_mw"] = cycle(ref_price, h, bat)[0]
    summary.loc[summary["gw"] == 0, "revenue_eur_mw"] = summary["price_taker_revenue_eur_mw"]

    local = table["timestamp_utc"].dt.tz_convert(TZ)
    table["hour_label"] = local.dt.strftime("%H:%M")
    table["timestamp_local"] = local.dt.strftime("%Y-%m-%d %H:%M")
    table["hour"] = local.dt.hour + local.dt.minute / 60
    return table, summary


if __name__ == "__main__":
    main()
