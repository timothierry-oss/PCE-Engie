"""Simulates a battery fleet scheduled by LP over several days and compares before/after.

    uv run python scripts/06_simulate_lp.py
    uv run python scripts/06_simulate_lp.py --start 2026-01-01 --end 2026-11-12

Period (default; --start/--end change it), GW, tranches and boundaries in config/base.yaml (section
simulation_lp); battery in the battery section. The curves of every day are needed
(scripts/02_download_curves.py). The assumptions are in pce68.dispatch.lp. Stores in reports/simulation_lp/
(YYYYMMDD = first and last day):

    quarter_hours_*.csv  price without and with the fleet, fleet power and energy in each period
    days_*.csv           summary per day (column analysed: the days at the edges do not count)
    tranches_*.csv       margin each tranche saw and revenue at final prices
    summary_*.csv        totals over the analysed days
    profile_*.png        price and fleet power over the whole period
    charge_*.png         stored energy and daily revenue per MW
    battery_*.png        state of charge and charging/discharging power of the fleet over the whole period
    simulation_lp_*.xlsx the same tables in tabs, with native Excel charts

They are OUTPUTS: fully regenerated every time (to work in Excel, make a copy; close Excel before running
again). Texts of figures and Excel in English, like the deliverable.
With --from-csv nothing is simulated: Excel and figures are rebuilt from the stored CSV files.
"""

from __future__ import annotations

import argparse
import time
from datetime import date, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference

from pce68.data.curves import prepare_days
from pce68.dispatch.battery import Battery
from pce68.dispatch.lp import dispatch_lp
from pce68.excel import F_NOTE, F_TITLE, F_TXT
from pce68.excel import table as excel_table
from pce68.features.metrics import daily_spread

ROOT = Path(__file__).resolve().parents[1]
TZ = "Europe/Madrid"
INK, INK_2, MUTED, GRIDLINE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
BLUE, ORANGE = "#1c5cab", "#eb6834"
MAX_DAYS_DETAILED = 31  # beyond this, quarter-hour charts are unreadable: one point per day


def style(ax) -> None:
    ax.grid(True, color=GRIDLINE, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=INK_2, labelsize=9)


def days_summary(t: pd.DataFrame, mw: float, bat: Battery, s0_total: float, analysed: set) -> pd.DataFrame:
    rows, previous = [], s0_total
    for d, g in t.groupby("day", sort=True):
        h = g["resolution_min"].to_numpy(float) / 60
        delta = g["mw"].to_numpy(float)
        discharged = float((np.clip(-delta, 0, None) * h).sum())
        rows.append({
            "day": d,
            "analysed": d in analysed,
            "revenue_eur": float((-delta * g["fleet_price"] * h).sum()),
            "energy_charged_mwh": float((np.clip(delta, 0, None) * h).sum()),
            "energy_discharged_mwh": discharged,
            "equivalent_cycles": discharged / (mw * bat.duration_hours),
            "stored_start_mwh": previous,
            "stored_end_mwh": float(g["stored_mwh"].iloc[-1]),
            "mean_price_base": float(g["base_price"].mean()),
            "mean_price_fleet": float(g["fleet_price"].mean()),
            "min_price_base": float(g["base_price"].min()),
            "min_price_fleet": float(g["fleet_price"].min()),
            "max_price_base": float(g["base_price"].max()),
            "max_price_fleet": float(g["fleet_price"].max()),
        })
        previous = float(g["stored_mwh"].iloc[-1])
    r = pd.DataFrame(rows)
    r["revenue_eur_mw"] = r["revenue_eur"] / mw
    for col, name in (("base_price", "spread_2h_base"), ("fleet_price", "spread_2h_fleet")):
        s = daily_spread(t.rename(columns={col: "price_es"}), bat.duration_hours)
        r[name] = s.iloc[:, 1].to_numpy()
    return r


def profile_figure(t: pd.DataFrame, gw: float, dropped: list, title: str, out: Path) -> None:
    x = t["local"].dt.tz_localize(None)
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(13, 7.5), sharex=True, height_ratios=[3, 2])
    ax.plot(x, t["base_price"], color=MUTED, lw=1.0, ls="--", label="no batteries")
    ax.plot(x, t["fleet_price"], color=BLUE, lw=1.2, label=f"{gw:g} GW of batteries")
    ax.set_ylabel("€/MWh", color=INK_2)
    ax.set_title(f"Spanish day-ahead price, {title}: before and after the battery fleet "
                 "(LP over the whole period)", loc="left", color=INK, fontsize=12)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="upper left")
    ax2.fill_between(x, t["mw"] / 1000, 0, step="post", color=BLUE, alpha=0.7, lw=0)
    ax2.axhline(0, color="#c3c2b7", lw=1)
    ax2.set_ylabel("GW on the grid", color=INK_2)
    ax2.set_title("Fleet: charging (+, extra demand) and discharging (−, extra supply). "
                  "Grey bands: boundary days, excluded from the results", loc="left", color=INK_2,
                  fontsize=10)
    for a in (ax, ax2):
        for d in dropped:
            start = pd.Timestamp(d)
            a.axvspan(start, start + pd.Timedelta(days=1), color=MUTED, alpha=0.12, lw=0)
        style(a)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def charge_figure(t: pd.DataFrame, days: pd.DataFrame, capacity_mwh: float, out: Path) -> None:
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(13, 6.5), height_ratios=[3, 2])
    if t["day"].nunique() > MAX_DAYS_DETAILED:
        d = by_day(t, capacity_mwh)
        ax.fill_between(d.index, d["soc_min"], d["soc_max"], step="mid", color=BLUE, alpha=0.2, lw=0,
                        label="range within the day")
        ax.step(d.index, d["soc_end"], where="mid", color=BLUE, lw=1.2, label="at midnight")
        ax.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="lower right", bbox_to_anchor=(1, 1.0),
                  ncols=2)
        ax.set_title("Energy stored in the fleet (daily range and value at midnight)", loc="left",
                     color=INK, fontsize=12)
        _date_axis(ax)
    else:
        ax.plot(t["local"].dt.tz_localize(None), 100 * t["stored_mwh"] / capacity_mwh, color=BLUE, lw=1.2)
        ax.set_title("Energy stored in the fleet (end of each quarter-hour)", loc="left", color=INK,
                     fontsize=12)
    ax.set_ylim(0, 100)
    ax.set_ylabel("% of fleet energy capacity", color=INK_2)
    a = days[days["analysed"]]
    ax2.bar(pd.to_datetime(a["day"]), a["revenue_eur_mw"], width=0.8, color=ORANGE)
    locator = mdates.AutoDateLocator()
    ax2.xaxis.set_major_locator(locator)
    ax2.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
    ax2.set_ylabel("€/MW installed", color=INK_2)
    ax2.set_title("Daily arbitrage revenue per installed MW (analysed days)", loc="left", color=INK_2,
                  fontsize=10)
    for x in (ax, ax2):
        style(x)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


SUMMARY_LABELS = {
    "analysed_days": ("Analysed days", "days"),
    "gw": ("Battery fleet", "GW"),
    "revenue_eur": ("Fleet arbitrage revenue", "€"),
    "revenue_eur_mw": ("Revenue per installed MW", "€/MW"),
    "revenue_eur_mw_day": ("Revenue per installed MW and day", "€/MW/day"),
    "price_taker_1mw_eur_mw_day": ("Single 1 MW battery that does not move prices (ceiling)", "€/MW/day"),
    "loss_pct": ("Revenue loss per MW of the fleet vs the single 1 MW battery", "%"),
    "cycles_per_day": ("Equivalent cycles per day", "cycles/day"),
    "stored_start_pct": ("Stored energy at the start of the analysed days", "% of capacity"),
    "stored_end_pct": ("Stored energy at the end of the analysed days", "% of capacity"),
    "stored_change_mwh": ("Change in stored energy over the analysed days", "MWh"),
    "stored_change_valued_eur": ("Same change, valued at the mean price with the fleet", "€"),
    "mean_price_base": ("Mean price, no batteries", "€/MWh"),
    "mean_price_fleet": ("Mean price, with the fleet", "€/MWh"),
    "spread_2h_base": ("Mean daily 2 h spread, no batteries", "€/MWh"),
    "spread_2h_fleet": ("Mean daily 2 h spread, with the fleet", "€/MWh"),
    "cycle_budget": ("Cycle budget over the whole period (boundary days included)", "cycles"),
    "cycles_tranche1": ("Cycles used by tranche 1 over the whole period", "cycles"),
}
DAY_COLUMNS = {
    "day": "Day",
    "analysed": "Analysed",
    "revenue_eur_mw": "Revenue per installed MW (€/MW)",
    "revenue_eur": "Fleet revenue (€)",
    "equivalent_cycles": "Equivalent cycles",
    "energy_charged_mwh": "Energy charged (MWh)",
    "energy_discharged_mwh": "Energy discharged (MWh)",
    "stored_start_mwh": "Stored energy at 00:00 (MWh)",
    "stored_end_mwh": "Stored energy at 24:00 (MWh)",
    "mean_price_base": "Mean price, no batteries (€/MWh)",
    "mean_price_fleet": "Mean price, with fleet (€/MWh)",
    "min_price_base": "Min price, no batteries",
    "min_price_fleet": "Min price, with fleet",
    "max_price_base": "Max price, no batteries",
    "max_price_fleet": "Max price, with fleet",
    "spread_2h_base": "2 h spread, no batteries (€/MWh)",
    "spread_2h_fleet": "2 h spread, with fleet (€/MWh)",
}
TRANCHE_COLUMNS = {
    "tranche": "Tranche",
    "mw": "MW",
    "active": "Active",
    "margin_seen_eur_mw": "Margin seen when placed (€/MW, whole period)",
    "final_revenue_eur_mw": "Revenue at final prices (€/MW, whole period)",
    "final_revenue_analysed_eur_mw": "Revenue at final prices (€/MW, analysed days)",
    "equivalent_cycles": "Equivalent cycles (whole period)",
}


def by_day(t: pd.DataFrame, capacity_mwh: float) -> pd.DataFrame:
    """Per day: minimum, maximum and 24:00 state of charge (%) and energy charged/discharged (GWh)."""
    h = t["resolution_min"].to_numpy(float) / 60
    g = pd.DataFrame({
        "day": pd.to_datetime(t["day"]),
        "soc": 100 * t["stored_mwh"].to_numpy(float) / capacity_mwh,
        "charged": np.clip(t["mw"].to_numpy(float), 0, None) * h / 1000,
        "discharged": np.clip(t["mw"].to_numpy(float), None, 0) * h / 1000,
    }).groupby("day")
    return pd.DataFrame({"soc_min": g["soc"].min(), "soc_max": g["soc"].max(), "soc_end": g["soc"].last(),
                         "charged_gwh": g["charged"].sum(), "discharged_gwh": g["discharged"].sum()})


def _date_axis(ax) -> None:
    locator = mdates.AutoDateLocator()
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))


def daily_battery_figure(t: pd.DataFrame, capacity_mwh: float, dropped: list, title: str, out: Path) -> None:
    d = by_day(t, capacity_mwh)
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(14, 8.5), sharex=True)
    ax.fill_between(d.index, d["soc_min"], d["soc_max"], step="mid", color=BLUE, alpha=0.2, lw=0,
                    label="range within the day (min to max)")
    ax.step(d.index, d["soc_end"], where="mid", color=BLUE, lw=1.3, label="at midnight (end of the day)")
    ax.set_ylim(0, 100)
    ax.set_ylabel("% of energy capacity", color=INK_2)
    ax.set_title(f"1. State of charge of the fleet, {title}", loc="left", color=INK, fontsize=12)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="lower right", bbox_to_anchor=(1, 1.0),
              ncols=2)
    ax2.bar(d.index, d["charged_gwh"], width=1.0, color=BLUE, lw=0, label="charged: the fleet buys")
    ax2.bar(d.index, d["discharged_gwh"], width=1.0, color=ORANGE, lw=0, label="discharged: the fleet sells")
    ax2.axhline(0, color="#c3c2b7", lw=1)
    ax2.set_ylabel("GWh per day", color=INK_2)
    ax2.set_title("2. Energy charged and discharged each day", loc="left", color=INK, fontsize=12)
    ax2.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="lower right", bbox_to_anchor=(1, 1.0),
               ncols=2)
    _date_axis(ax2)
    for a in (ax, ax2):
        for day in dropped:
            start = pd.Timestamp(day)
            half_day = pd.Timedelta(hours=12)
            a.axvspan(start - half_day, start + half_day, color=MUTED, alpha=0.25, lw=0)
        style(a)
    fig.text(0.01, 0.01,
             "How to read it: one point or bar per day. Panel 1: the shaded band shows how far the stored "
             "energy goes up and down within each day\n(usually from near 0 % to 100 %: about one full cycle "
             "a day); the line is what is left at midnight and carried to the next day.\n"
             f"Panel 2: energy bought (blue) and sold (orange) each day; bought > sold because of losses. "
             f"100 % = {capacity_mwh:,.0f} MWh. Grey: boundary days, excluded. Perfect foresight.",
             fontsize=9, color=INK_2, va="bottom")
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(out, dpi=150)
    plt.close(fig)


def battery_figure(t: pd.DataFrame, capacity_mwh: float, dropped: list, title: str, out: Path) -> None:
    if t["day"].nunique() > MAX_DAYS_DETAILED:
        daily_battery_figure(t, capacity_mwh, dropped, title, out)
        return
    x = t["local"].dt.tz_localize(None)
    gw = t["mw"] / 1000
    soc = 100 * t["stored_mwh"] / capacity_mwh
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(14, 8.5), sharex=True)
    ax.fill_between(x, soc, 0, step="post", color=BLUE, alpha=0.2, lw=0)
    ax.step(x, soc, where="post", color=BLUE, lw=1.3, label="energy stored in the fleet")
    ax.set_ylim(0, 100)
    ax.set_ylabel("% of energy capacity", color=INK_2)
    ax.set_title(f"1. State of charge of the fleet, {title}", loc="left", color=INK, fontsize=12)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="lower right", bbox_to_anchor=(1, 1.0))
    ax2.fill_between(x, gw.clip(lower=0), 0, step="post", color=BLUE, lw=0,
                     label="charging: the fleet buys (extra demand)")
    ax2.fill_between(x, gw.clip(upper=0), 0, step="post", color=ORANGE, lw=0,
                     label="discharging: the fleet sells (extra supply)")
    ax2.axhline(0, color="#c3c2b7", lw=1)
    ax2.set_ylabel("GW on the grid", color=INK_2)
    ax2.set_title("2. Charging and discharging power", loc="left", color=INK, fontsize=12)
    ax2.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="lower right", bbox_to_anchor=(1, 1.0),
               ncols=2)
    ax2.xaxis.set_major_locator(mdates.DayLocator())
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    for a in (ax, ax2):
        for d in dropped:
            start = pd.Timestamp(d)
            a.axvspan(start, start + pd.Timedelta(days=1), color=MUTED, alpha=0.12, lw=0)
        style(a)
    fig.text(0.01, 0.01,
             "How to read it: each day the fleet charges in the midday solar trough (blue, panel 2) "
             "until the stored energy reaches 100 % (panel 1),\nthen discharges in the evening and early "
             "morning (orange). When panel 1 stays high at midnight, energy is carried to the next day.\n"
             f"100 % = {capacity_mwh:,.0f} MWh. Grey bands: boundary days (start and end at 50 %), excluded "
             "from the results. Perfect foresight of prices over the whole period.",
             fontsize=9, color=INK_2, va="bottom")
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(out, dpi=150)
    plt.close(fig)


# ESIOS market conditions (scripts/07_download_fundamentals.py): parquet column -> title in the Excel file.
# Mean MW of each quarter-hour; peninsular except combined cycles (national).
FUNDAMENTALS = {
    "demand": "Demand (MW)",
    "wind": "Wind (MW)",
    "solar_pv": "Solar PV (MW)",
    "solar_thermal": "Solar thermal (MW)",
    "nuclear": "Nuclear (MW)",
    "combined_cycle": "Combined cycle, national (MW)",
    "coal": "Coal (MW)",
    "cogeneration": "Cogeneration and other (MW)",
    "hydro_gen": "Hydro generation (MW)",
    "pumped_generation": "Pumped storage generating (MW)",
    "pumped_consumption": "Pumped storage pumping (MW, negative)",
    "hydro": "Hydro net of pumping (MW)",
    "net_imports": "Net imports (MW, + = import)",
    "residual_demand": "Residual demand = demand - wind - solar PV (MW)",
}
DAILY_FUNDAMENTALS = ["demand", "wind", "solar_pv", "residual_demand", "pumped_consumption", "net_imports"]


def read_fundamentals(t: pd.DataFrame) -> pd.DataFrame | None:
    """Market conditions aligned with the periods of `t` (columns named as in the parquet)."""
    path = ROOT / "data" / "processed" / "fundamentals.parquet"
    if not path.exists():
        print("No market conditions: run scripts/07_download_fundamentals.py")
        return None
    f = pd.read_parquet(path)
    f["timestamp_utc"] = pd.to_datetime(f["timestamp_utc"], utc=True)
    cols = [c for c in FUNDAMENTALS if c in f]
    m = t[["timestamp_utc"]].merge(f[["timestamp_utc", *cols]], on="timestamp_utc", how="left")
    missing = int(m[cols].isna().any(axis=1).sum())
    if missing:
        print(f"Warning: {missing} of {len(m)} quarter-hours without complete market conditions")
    return m[cols].reset_index(drop=True)


def _series(ws, col: int, row0: int, row1: int, title: str):
    from openpyxl.chart import Series

    return Series(Reference(ws, min_col=col, min_row=row0, max_row=row1), title=title)


def battery_sheet(wb, t: pd.DataFrame, days: pd.DataFrame, capacity: float) -> None:
    """Battery tab: chart of charging/discharging and state of charge, text to read it and its data."""
    ws = wb.create_sheet("Battery")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Battery fleet: charging, discharging and state of charge"
    ws["A1"].font = F_TITLE

    # chart data below it (row 40), with charging and discharging in separate series. For more than a
    # month, one point per day: 96 bars per day would be unreadable (and heavy for Excel)
    table_row = 40
    daily = t["day"].nunique() > MAX_DAYS_DETAILED
    if daily:
        h = t["resolution_min"].to_numpy(float) / 60
        e = pd.DataFrame({"day": t["day"], "c": t["mw"].clip(lower=0) * h, "d": t["mw"].clip(upper=0) * h})
        e = e.groupby("day").sum()
        b = pd.DataFrame({
            "Day": [f"{pd.Timestamp(x):%d/%m}" for x in e.index],
            "Energy charged (MWh)": e["c"].to_numpy(),
            "Energy discharged (MWh)": e["d"].to_numpy(),
            "Stored energy at 24:00 (% of capacity)": (100 * t.groupby("day")["stored_mwh"].last()
                                                         / capacity).to_numpy(),
        })
        skip, x_axis, y_axis = 7, "day (one label per week)", "MWh per day (+ charged, − discharged)"
    else:
        b = pd.DataFrame({
            "Time (local)": t["local"].dt.strftime("%d/%m %H:%M").to_numpy(),
            "Charging (MW)": t["mw"].clip(lower=0).to_numpy(),
            "Discharging (MW)": t["mw"].clip(upper=0).to_numpy(),
            "State of charge (% of capacity)": (100 * t["stored_mwh"] / capacity).to_numpy(),
        })
        skip, x_axis = 96, "local time (one label per day, at 00:00)"
        y_axis = "MW on the grid (+ charging, − discharging)"
    ws.cell(row=table_row - 1, column=1, value="Chart data").font = F_TITLE
    last = excel_table(ws, table_row, b, {c: "#,##0.0" for c in b.columns[1:]})

    bars = BarChart()
    bars.type, bars.grouping, bars.overlap, bars.gapWidth = "col", "stacked", 100, 0
    bars.title, bars.height, bars.width = "Battery fleet: power and state of charge", 16, 30
    for j, colour in ((2, BLUE), (3, ORANGE)):
        bars.add_data(Reference(ws, min_col=j, min_row=table_row, max_row=last), titles_from_data=True)
        s = bars.series[-1]
        s.invertIfNegative = False
        s.graphicalProperties.solidFill = colour.lstrip("#")
        s.graphicalProperties.line.solidFill = colour.lstrip("#")
    bars.set_categories(Reference(ws, min_col=1, min_row=table_row + 1, max_row=last))
    bars.y_axis.title, bars.x_axis.title = y_axis, x_axis
    bars.x_axis.tickLblSkip = bars.x_axis.tickMarkSkip = skip
    line = LineChart()
    line.add_data(Reference(ws, min_col=4, min_row=table_row, max_row=last), titles_from_data=True)
    line.series[0].graphicalProperties.line.solidFill = INK.lstrip("#")
    line.series[0].graphicalProperties.line.width = 19050  # 1.5 pt
    line.series[0].smooth = False
    line.y_axis.axId = 200
    line.y_axis.title = "Stored energy (% of capacity)"
    line.y_axis.scaling.min, line.y_axis.scaling.max = 0, 100
    line.y_axis.crosses = "max"
    bars.x_axis.delete = bars.y_axis.delete = line.y_axis.delete = False
    bars += line
    bars.legend.position = "b"
    ws.add_chart(bars, "A3")

    # text to read the chart, to its right
    a = days[days["analysed"]]
    night = a[a["stored_end_mwh"] >= 0.5 * capacity]
    if len(night) <= 10:
        carried = "Analysed days ending at 50 % or more: " + (", ".join(
            f"{pd.Timestamp(d):%d/%m} ({100 * c / capacity:.0f} %)"
            for d, c in zip(night["day"], night["stored_end_mwh"], strict=True)) or "none") + "."
    else:
        carried = f"{len(night)} of the {len(a)} analysed days end at 50 % or more (Days sheet)."
    if daily:
        reading = [
            ("Blue bars, above zero: energy the fleet CHARGED that day. It buys electricity, which", F_TXT),
            ("adds demand on the market (MWh, left axis).", F_TXT),
            ("Orange bars, below zero: energy the fleet DISCHARGED that day. It sells electricity,", F_TXT),
            ("which adds supply on the market (MWh, left axis).", F_TXT),
            ("Dark line: energy left in the whole fleet at midnight (end of each day), as a % of its", F_TXT),
            (f"capacity (right axis, 0-100 %; 100 % = {capacity:,.0f} MWh).", F_TXT),
            ("", F_TXT),
            ("What it shows", F_TITLE),
            ("One day per bar. Charged energy is larger than discharged energy because of the", F_TXT),
            ("losses (round-trip efficiency). Small bars: days with little to gain (flat prices) or", F_TXT),
            ("days where the cycle budget is kept for better days.", F_TXT),
            ("When the line is high, energy is carried over to the next day.", F_TXT),
            ("For the quarter-hour detail, see the Quarter-hours sheet and battery_*.png.", F_TXT),
        ]
    else:
        reading = [
            ("Blue bars, above zero: the fleet is CHARGING. It buys electricity, which adds demand", F_TXT),
            ("on the market (MW, left axis).", F_TXT),
            ("Orange bars, below zero: the fleet is DISCHARGING. It sells electricity, which adds", F_TXT),
            ("supply on the market (MW, left axis).", F_TXT),
            ("Dark line: energy stored in the whole fleet at the end of each quarter-hour, as a % of", F_TXT),
            (f"its capacity (right axis, 0-100 %; 100 % = {capacity:,.0f} MWh).", F_TXT),
            ("", F_TXT),
            ("What it shows", F_TITLE),
            ("Each day the fleet charges in the midday solar trough, when prices are low, until the", F_TXT),
            ("line reaches 100 %. It then discharges in the evening and early morning, when prices", F_TXT),
            ("are high, and the line falls back.", F_TXT),
            ("When the line stays high at midnight, energy is carried over to the next day.", F_TXT),
        ]
    texts = [
        ("How to read this chart", F_TITLE),
        *reading,
        (carried, F_TXT),
        (f"Maximum charging power: {t['mw'].max():,.0f} MW; maximum discharging power: "
         f"{-t['mw'].min():,.0f} MW.", F_TXT),
        ("", F_TXT),
        ("Good to know", F_TITLE),
        ("The first and last days are boundary days: the fleet must start and end at 50 %.", F_TXT),
        ("They are excluded from all totals (Summary and Days sheets).", F_TXT),
        ("Plan computed with perfect foresight of prices over the whole period.", F_TXT),
        (f"Data of the chart: table below it (row {table_row}); more columns in the Quarter-hours sheet.",
         F_NOTE),
    ]
    for i, (txt, font) in enumerate(texts):
        ws.cell(row=3 + i, column=15, value=txt or None).font = font
    ws.column_dimensions["O"].width = 92


def export_excel(t, days, tranches, summary, fund, params: dict, capacity: float, out: Path) -> None:
    """Workbook with the results in tabs and native Excel charts (texts in English)."""
    eur = "#,##0.00"
    wb = Workbook()

    ws = wb.active
    ws.title = "Read me"
    ws.sheet_view.showGridLines = False
    ws["A1"] = f"Battery fleet planned by linear programming, {params['period']}"
    ws["A1"].font = F_TITLE
    texts = [
        "Generated by scripts/06_simulate_lp.py. This file is an OUTPUT: it is fully regenerated",
        "every time the script runs. Save a copy under another name to work on it by hand.",
        "",
        "Sheets:",
        "  Summary        totals over the analysed days",
        "  Battery        chart of the fleet's charging/discharging power and state of charge",
        "  Days           one row per day (boundary days are flagged and excluded from the totals)",
        "  Tranches       margin each tranche saw when it was placed, and its revenue at final prices",
        "  Quarter-hours  price without and with the fleet, fleet power, stored energy and market conditions",
        "",
        "Market conditions: ESIOS (Red Eléctrica) 'T.Real' indicators, mean MW of each quarter-hour,",
        "  peninsular system except combined cycle (national). Pumped-storage pumping is negative;",
        "  net imports are positive when Spain imports (sign deduced from the demand balance).",
        "  The Days sheet repeats the daily means of the main ones.",
        "",
        "Parameters:",
        *[f"  {k}: {v}" for k, v in params.items()],
        "",
        "Main assumptions (details in src/pce68/dispatch/lp.py):",
        "  perfect foresight over the whole period (overestimates revenue and price impact);",
        "  stored energy fixed at the boundaries; cycle budget of about one cycle per day;",
        "  tranches placed one after another, never re-optimised, each one a price-taker;",
        "  fixed interconnection flows; pumped hydro and the other bids do not react to the batteries.",
        "  'Single 1 MW battery': a battery too small to move prices, i.e. the revenue ceiling.",
    ]
    for i, txt in enumerate(texts):
        ws.cell(row=3 + i, column=1, value=txt).font = F_TXT if txt else F_NOTE
    ws.column_dimensions["A"].width = 100

    ws = wb.create_sheet("Summary")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Totals over the analysed days"
    ws["A1"].font = F_TITLE
    v = dict(summary.iloc[0])
    v["loss_pct"] = 100 * (1 - v["revenue_eur_mw_day"] / v["price_taker_1mw_eur_mw_day"])
    df = pd.DataFrame([{"Indicator": e, "Value": v[k], "Unit": u} for k, (e, u) in SUMMARY_LABELS.items()])
    excel_table(ws, 3, df, {"Value": eur})
    ws.column_dimensions["A"].width = 62

    ws = wb.create_sheet("Days")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Results per day"
    ws["A2"] = "Boundary days carry the 50 % stored-energy conditions: not analysed."
    ws["A1"].font, ws["A2"].font = F_TITLE, F_NOTE
    d = days[list(DAY_COLUMNS)].rename(columns=DAY_COLUMNS)
    d["Day"] = pd.to_datetime(d["Day"]).dt.strftime("%d/%m/%Y")
    d["Analysed"] = np.where(days["analysed"], "yes", "no (boundary)")
    if fund is not None:
        cols = [c for c in DAILY_FUNDAMENTALS if c in fund]
        means = fund[cols].groupby(t["day"].to_numpy()).mean().reindex(days["day"])
        for c in cols:
            d[f"Mean {FUNDAMENTALS[c][0].lower()}{FUNDAMENTALS[c][1:]}"] = means[c].to_numpy()
    last = excel_table(ws, 4, d, {c: eur for c in d.columns if c not in ("Day", "Analysed")})
    ws.freeze_panes = "C5"
    rows = 5 + np.flatnonzero(days["analysed"].to_numpy())
    i0, i1 = int(rows[0]), int(rows[-1])
    col = {c: j for j, c in enumerate(d.columns, start=1)}
    ch = BarChart()
    ch.title, ch.height, ch.width, ch.legend = "Daily revenue per installed MW (analysed days)", 9, 18, None
    ch.y_axis.title = "€/MW"
    ch.series.append(_series(ws, col["Revenue per installed MW (€/MW)"], i0, i1, "Revenue"))
    ch.set_categories(Reference(ws, min_col=1, min_row=i0, max_row=i1))
    ch.x_axis.delete = ch.y_axis.delete = False
    ws.add_chart(ch, f"A{last + 3}")
    ch = LineChart()
    ch.title, ch.height, ch.width = "Daily 2 h spread (€/MWh)", 9, 18
    for c in ("2 h spread, no batteries (€/MWh)", "2 h spread, with fleet (€/MWh)"):
        ch.series.append(_series(ws, col[c], i0, i1, c.split(" (")[0]))
    ch.set_categories(Reference(ws, min_col=1, min_row=i0, max_row=i1))
    ch.x_axis.delete = ch.y_axis.delete = False
    ws.add_chart(ch, f"H{last + 3}")

    ws = wb.create_sheet("Tranches")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Tranches of the fleet"
    ws["A2"] = "Placed one after another; each sees the prices left by the previous ones, never re-optimised."
    ws["A1"].font, ws["A2"].font = F_TITLE, F_NOTE
    tr = tranches[list(TRANCHE_COLUMNS)].rename(columns=TRANCHE_COLUMNS)
    tr["Active"] = np.where(tranches["active"], "yes", "no")
    last = excel_table(ws, 4, tr, {c: eur for c in tr.columns if c not in ("Tranche", "Active")})
    ch = BarChart()
    ch.title, ch.height, ch.width = "Margin seen when placed vs revenue at final prices (€/MW)", 9, 22
    for c in ("Margin seen when placed (€/MW, whole period)", "Revenue at final prices (€/MW, whole period)"):
        ch.series.append(_series(ws, list(tr.columns).index(c) + 1, 5, last, c.split(" (")[0]))
    ch.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    ch.x_axis.title = "tranche"
    ch.x_axis.delete = ch.y_axis.delete = False
    ws.add_chart(ch, "I4")

    ws = wb.create_sheet("Quarter-hours")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Quarter-hour results"
    ws["A2"] = "Fleet power: positive = charging (extra demand), negative = discharging."
    ws["A1"].font, ws["A2"].font = F_TITLE, F_NOTE
    analysed = set(days.loc[days["analysed"], "day"])
    q = pd.DataFrame({
        "Local time": t["local"].dt.strftime("%Y-%m-%d %H:%M"),
        "Analysed": np.where(t["day"].isin(analysed), "yes", "no"),
        "Price, no batteries (€/MWh)": t["base_price"],
        "Price, with fleet (€/MWh)": t["fleet_price"],
        "Fleet power (MW)": t["mw"],
        "Stored energy (MWh)": t["stored_mwh"],
        "Stored energy (% of capacity)": 100 * t["stored_mwh"] / capacity,
    })
    if fund is not None:
        q = pd.concat([q.reset_index(drop=True), fund.rename(columns=FUNDAMENTALS)], axis=1)
    last = excel_table(ws, 4, q, {c: eur for c in q.columns if c not in ("Local time", "Analysed")})
    ws.freeze_panes = "B5"
    ch = LineChart()
    ch.title, ch.height, ch.width = "Day-ahead price without and with the fleet (€/MWh)", 12, 32
    ch.add_data(Reference(ws, min_col=3, max_col=4, min_row=4, max_row=last), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    ch.x_axis.delete = ch.y_axis.delete = False
    ws.add_chart(ch, "W4")

    battery_sheet(wb, t, days, capacity)
    wb.move_sheet("Battery", offset=-(len(wb.sheetnames) - 3))  # right after Summary

    wb.save(out)


def simulate(sim: dict, bat: Battery, all_days: list, analysed: list, cycles: float, mw: float):
    """Runs the LP and returns the tables per period, per day, per tranche and the summary."""
    t0 = time.perf_counter()
    curves = prepare_days(ROOT / "data" / "processed" / "curves", all_days)
    base = curves.prices()
    print(f"Curves prepared: {len(curves.periods)} periods, {time.perf_counter() - t0:.0f} s")
    t0 = time.perf_counter()
    r = dispatch_lp(curves, mw, bat, float(sim["step_mw"]), cycles,
                    float(sim["boundary_charge"]), float(sim["penalty_eur_mwh"]))
    print(f"Simulation: {len(all_days)} days, {len(r)} periods, {len(r.attrs['tranches'])} tranches, "
          f"{time.perf_counter() - t0:.0f} s")

    t = r[["timestamp_utc", "resolution_min"]].copy()
    t["local"] = t["timestamp_utc"].dt.tz_convert(TZ)
    t["day"] = t["local"].dt.date
    t["base_price"], t["fleet_price"] = base, r["price_eur_mwh"].to_numpy(float)
    t["mw"], t["stored_mwh"] = r["delta_mw"].to_numpy(float), r["stored_mwh"].to_numpy(float)
    h = t["resolution_min"].to_numpy(float) / 60
    capacity = mw * bat.duration_hours
    s0_total = capacity * float(sim["boundary_charge"])

    days = days_summary(t, mw, bat, s0_total, set(analysed))
    window = np.isin(t["day"], analysed)
    a = days[days["analysed"]]

    plans = r.attrs["plans"]
    tranches = r.attrs["tranches"].copy()
    p_final = t["fleet_price"].to_numpy(float)
    tranches["final_revenue_eur_mw"] = [-(pl * p_final * h).sum() for pl in plans]
    tranches["final_revenue_analysed_eur_mw"] = [-(pl * p_final * h)[window].sum() for pl in plans]
    tranches["equivalent_cycles"] = [(np.clip(-pl, 0, None) * h).sum() / bat.duration_hours for pl in plans]

    stored_start, stored_end = float(a["stored_start_mwh"].iloc[0]), float(a["stored_end_mwh"].iloc[-1])
    mean_price_window = float(t.loc[window, "fleet_price"].mean())
    summary = pd.DataFrame([{
        "analysed_days": len(a),
        "gw": float(sim["gw"]),
        "revenue_eur": a["revenue_eur"].sum(),
        "revenue_eur_mw": a["revenue_eur"].sum() / mw,
        "revenue_eur_mw_day": a["revenue_eur"].sum() / mw / len(a),
        "price_taker_1mw_eur_mw_day": float(-(plans[0] * base * h)[window].sum()) / len(a),
        "cycles_per_day": a["equivalent_cycles"].mean(),
        "stored_start_pct": 100 * stored_start / capacity,
        "stored_end_pct": 100 * stored_end / capacity,
        "stored_change_mwh": stored_end - stored_start,
        "stored_change_valued_eur": (stored_end - stored_start) * mean_price_window,
        "mean_price_base": float(t.loc[window, "base_price"].mean()),
        "mean_price_fleet": mean_price_window,
        "spread_2h_base": a["spread_2h_base"].mean(),
        "spread_2h_fleet": a["spread_2h_fleet"].mean(),
        "cycle_budget": cycles,
        "cycles_tranche1": float(tranches["equivalent_cycles"].iloc[0]),
    }])

    return t, days, tranches, summary


def read_csv(folder: Path, suffix: str):
    """The tables of an already stored simulation (to rebuild Excel and figures without simulating)."""
    t = pd.read_csv(folder / f"quarter_hours_{suffix}.csv").drop(columns=["timestamp_local"])
    t["timestamp_utc"] = pd.to_datetime(t["timestamp_utc"], utc=True)
    t["local"] = t["timestamp_utc"].dt.tz_convert(TZ)
    t["day"] = t["local"].dt.date
    days = pd.read_csv(folder / f"days_{suffix}.csv")
    days["day"] = pd.to_datetime(days["day"]).dt.date
    tranches = pd.read_csv(folder / f"tranches_{suffix}.csv")
    return t, days, tranches, pd.read_csv(folder / f"summary_{suffix}.csv")


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    sim = cfg["simulation_lp"]
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=date.fromisoformat, default=date.fromisoformat(str(sim["start"])))
    p.add_argument("--end", type=date.fromisoformat, default=date.fromisoformat(str(sim["end"])))
    p.add_argument("--from-csv", action="store_true",
                   help="do not simulate: rebuild Excel and figures from the stored CSV files")
    args = p.parse_args()
    bat = Battery(**cfg["battery"])
    start, end = args.start, args.end
    all_days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    k = int(sim["boundary_days_dropped"])
    analysed, dropped = all_days[k:len(all_days) - k], all_days[:k] + all_days[len(all_days) - k:]
    cycles = bat.max_cycles_per_year * len(all_days) / 365
    mw = float(sim["gw"]) * 1000
    capacity = mw * bat.duration_hours

    folder = ROOT / "reports" / "simulation_lp"
    folder.mkdir(parents=True, exist_ok=True)
    suffix = f"{start:%Y%m%d}_{end:%Y%m%d}"
    if args.from_csv:
        t, days, tranches, summary = read_csv(folder, suffix)
    else:
        t, days, tranches, summary = simulate(sim, bat, all_days, analysed, cycles, mw)
        t.assign(timestamp_local=t["local"].dt.strftime("%Y-%m-%d %H:%M")).drop(columns=["local"]).to_csv(
            folder / f"quarter_hours_{suffix}.csv", index=False, float_format="%.3f")
        days.to_csv(folder / f"days_{suffix}.csv", index=False, float_format="%.2f")
        tranches.to_csv(folder / f"tranches_{suffix}.csv", index=False, float_format="%.2f")
        summary.to_csv(folder / f"summary_{suffix}.csv", index=False, float_format="%.2f")
    a = days[days["analysed"]]

    title = f"{start:%d/%m/%Y}–{end:%d/%m/%Y}"
    profile_figure(t, float(sim["gw"]), dropped, title, folder / f"profile_{suffix}.png")
    charge_figure(t, days, capacity, folder / f"charge_{suffix}.png")
    battery_figure(t, capacity, dropped, title, folder / f"battery_{suffix}.png")
    params = {
        "period": title,
        "analysed days": f"{analysed[0]:%d/%m/%Y}–{analysed[-1]:%d/%m/%Y} ({len(analysed)} days)",
        "battery fleet": f"{float(sim['gw']):g} GW in tranches of {float(sim['step_mw']):g} MW",
        "battery": f"{bat.duration_hours:g} h, round-trip efficiency {bat.round_trip_efficiency:g}",
        "cycle budget": f"{cycles:g} cycles over the period ({bat.max_cycles_per_year} per year)",
        "stored energy at both ends": f"{100 * float(sim['boundary_charge']):g} %",
    }
    fund = read_fundamentals(t)
    export_excel(t, days, tranches, summary, fund, params, capacity, folder / f"simulation_lp_{suffix}.xlsx")

    pd.set_option("display.width", 200)
    print("\nSummary per day (analysed):")
    cols = ["day", "revenue_eur_mw", "equivalent_cycles", "mean_price_base", "mean_price_fleet",
            "spread_2h_base", "spread_2h_fleet"]
    print(a[cols].round(2).to_string(index=False))
    print("\nTotals over the analysed days:")
    print(summary.T.round(2).to_string(header=False))
    print("\nTranches:")
    print(tranches.round(2).to_string(index=False))
    print(f"\nSaved to {folder.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
