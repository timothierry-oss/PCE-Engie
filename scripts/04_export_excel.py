"""Exports the exploratory analysis to Excel.

    uv run python scripts/04_export_excel.py            # with the data of 01_download_omie.py
    uv run python scripts/04_export_excel.py --demo     # synthetic prices, for testing

The file it generates is an OUTPUT, not a store: it is fully regenerated every time and never edited by
hand. The raw data live in data/processed as parquet, which the analysis and the models read.

Sheets (the Excel texts are in English, like the deliverable):
    Read me         what this is and when it was generated
    By regime       why one cannot train on the whole series
    Yearly          price, dispersion, hours at zero and spread per year
    Monthly         the same series by month, with a chart
    Hourly profile  mean price by hour and year: the duck curve
"""

from __future__ import annotations

import argparse
import logging
from datetime import date
from pathlib import Path

import numpy as np
import openpyxl.utils
import pandas as pd
import yaml
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference

from pce68.dispatch.battery import Battery, simulate_price_taker
from pce68.excel import F_NOTE, F_TITLE, F_TXT, table
from pce68.features.metrics import daily_spread
from pce68.features.regimes import annotate, summary

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
# Regime names shown in the Excel file
REGIME_LABELS = {
    "pre_crisis": "Pre-crisis",
    "gas_crisis": "Gas crisis",
    "iberian_exception": "Iberian exception",
    "normalisation": "Normalisation",
}


def demo_prices(years: range) -> pd.DataFrame:
    """Synthetic series with a solar shape and a different level per regime (for --demo only)."""
    rng = np.random.default_rng(7)
    frames = []
    for year in years:
        idx = pd.date_range(f"{year}-01-01", f"{year}-12-31 23:45", freq="15min", tz="Europe/Madrid")
        h = idx.hour + idx.minute / 60
        level = {2021: 90, 2022: 180, 2023: 110, 2024: 65, 2025: 60, 2026: 55}.get(year, 60)
        trough = 45 * np.clip(np.sin(np.pi * (h - 7) / 12), 0, None) * (1 + (year - 2021) * 0.12)
        peak = 20 * np.exp(-((h - 21) ** 2) / 3)
        p = level - trough + peak + rng.normal(0, 8, len(idx))
        frames.append(
            pd.DataFrame({"timestamp_utc": idx.tz_convert("UTC"), "price_es": p, "resolution_min": 15})
        )
    return pd.concat(frames, ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()

    config = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    bat = Battery(**config["battery"])

    if args.demo:
        log.info("DEMO MODE: synthetic prices, not real data.")
        prices = demo_prices(range(2021, 2027))
        source = "DEMO · synthetic prices. These are NOT market data."
    else:
        path = ROOT / config["data"]["processed_dir"] / "omie_prices.parquet"
        if not path.exists():
            raise SystemExit(f"{path} does not exist. Run scripts/01_download_omie.py first, or use --demo.")
        prices = pd.read_parquet(path)
        source = "OMIE day-ahead market prices, downloaded with scripts/01_download_omie.py."

    prices = annotate(prices)
    local = prices["timestamp_utc"].dt.tz_convert("Europe/Madrid")
    prices["year"] = local.dt.year
    prices["month"] = local.dt.strftime("%Y-%m")
    prices["hour"] = local.dt.hour
    prices["hours"] = prices["resolution_min"] / 60.0

    log.info("Computing daily spreads...")
    spread2 = daily_spread(prices, 2.0).rename(columns={"spread_2h": "spread"})
    spread2["year"] = pd.to_datetime(spread2["local_day"]).dt.year
    spread2["month"] = pd.to_datetime(spread2["local_day"]).dt.to_period("M").astype(str)

    log.info("Simulating the battery dispatch...")
    revenue = simulate_price_taker(prices, bat)
    revenue["year"] = pd.to_datetime(revenue["day"]).dt.year

    # ── Yearly
    yearly = prices.groupby("year").apply(
        lambda g: pd.Series(
            {
                "Hours of data": g["hours"].sum(),
                "Mean price (€/MWh)": g["price_es"].mean(),
                "Median (€/MWh)": g["price_es"].median(),
                "Std. dev. (€/MWh)": g["price_es"].std(),
                "Minimum (€/MWh)": g["price_es"].min(),
                "Maximum (€/MWh)": g["price_es"].max(),
                "Hours at price ≤ 0": g.loc[g["price_es"] <= 0, "hours"].sum(),
            }
        ),
        include_groups=False,
    )
    yearly["% hours at price ≤ 0"] = yearly["Hours at price ≤ 0"] / yearly["Hours of data"]
    yearly["Mean 2 h spread (€/MWh)"] = spread2.groupby("year")["spread"].mean()
    yearly["2 h battery revenue (€/MW/year)"] = revenue.groupby("year")["revenue_eur_per_mw"].sum()
    yearly = yearly.reset_index().rename(columns={"year": "Year"})
    yearly["Year"] = yearly["Year"].astype(str)

    # ── Monthly
    monthly = prices.groupby("month").apply(
        lambda g: pd.Series(
            {
                "Mean price (€/MWh)": g["price_es"].mean(),
                "Hours at price ≤ 0": g.loc[g["price_es"] <= 0, "hours"].sum(),
            }
        ),
        include_groups=False,
    )
    monthly["Mean 2 h spread (€/MWh)"] = spread2.groupby("month")["spread"].mean()
    monthly = monthly.reset_index().rename(columns={"month": "Month"})

    # ── Hourly profile
    profile = (
        prices.pivot_table(index="hour", columns="year", values="price_es", aggfunc="mean")
        .reset_index()
        .rename(columns={"hour": "Hour"})
    )
    profile.columns = [str(c) for c in profile.columns]

    # ── Regimes
    reg = summary(prices)
    reg["regime"] = reg["regime"].map(REGIME_LABELS).fillna(reg["regime"])
    reg = reg.rename(
        columns={
            "regime": "Regime",
            "periods": "Periods",
            "first_day": "From",
            "last_day": "To",
            "mean_price": "Mean price (€/MWh)",
            "max_price": "Maximum price (€/MWh)",
        }
    )

    # ── Writing
    wb = Workbook()
    eur = "#,##0.00"
    pct = "0.0%"

    ws = wb.active
    ws.title = "Read me"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 100
    ws["A1"] = "Project 68 · Exploratory analysis of the Spanish day-ahead market"
    ws["A1"].font = F_TITLE
    texts = [
        f"Generated on {date.today():%d/%m/%Y} by scripts/04_export_excel.py",
        source,
        "",
        "This file is an OUTPUT: it is fully regenerated every time the script runs.",
        "Do not edit it by hand: the next run overwrites any change. Save a copy to work on it.",
        "",
        "Raw data live in data/processed/omie_prices.parquet, which is what the analysis and",
        "the models read. Excel only gets the aggregates a person can read: half a million",
        "quarter-hourly rows would not be useful here.",
        "",
        "Figures are values computed in Python, not formulas: traceability lives in the code",
        "and in version control, not in the cells.",
    ]
    for i, t in enumerate(texts):
        ws.cell(row=3 + i, column=1, value=t).font = F_TXT if t else F_NOTE

    ws = wb.create_sheet("By regime")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "The five years of data are not a single market"
    ws["A1"].font = F_TITLE
    ws["A2"] = (
        "Training on the whole series mixes regimes that no longer exist. "
        "Only 'Normalisation' represents the market we project to 2031."
    )
    ws["A2"].font = F_NOTE
    table(ws, 4, reg, {"Mean price (€/MWh)": eur, "Maximum price (€/MWh)": eur})

    ws = wb.create_sheet("Yearly")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Yearly summary"
    ws["A1"].font = F_TITLE
    table(
        ws,
        3,
        yearly,
        {
            "Mean price (€/MWh)": eur,
            "Median (€/MWh)": eur,
            "Std. dev. (€/MWh)": eur,
            "Minimum (€/MWh)": eur,
            "Maximum (€/MWh)": eur,
            "Hours of data": "#,##0",
            "Hours at price ≤ 0": "#,##0",
            "% hours at price ≤ 0": pct,
            "Mean 2 h spread (€/MWh)": eur,
            "2 h battery revenue (€/MW/year)": "#,##0",
        },
    )

    ws = wb.create_sheet("Monthly")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Monthly series"
    ws["A1"].font = F_TITLE
    last = table(
        ws,
        3,
        monthly,
        {"Mean price (€/MWh)": eur, "Hours at price ≤ 0": "#,##0", "Mean 2 h spread (€/MWh)": eur},
    )
    ch = LineChart()
    ch.title = "Mean price and capturable spread (€/MWh)"
    ch.height, ch.width = 9, 24
    ch.add_data(Reference(ws, min_col=2, max_col=2, min_row=3, max_row=last), titles_from_data=True)
    ch.add_data(Reference(ws, min_col=4, max_col=4, min_row=3, max_row=last), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=4, max_row=last))
    ws.add_chart(ch, "F3")

    ws = wb.create_sheet("Hourly profile")
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Mean price by hour of the day"
    ws["A1"].font = F_TITLE
    ws["A2"] = "The midday dip that deepens year after year is solar cannibalisation."
    ws["A2"].font = F_NOTE
    last = table(ws, 4, profile, {c: eur for c in profile.columns if c != "Hour"})
    ch = LineChart()
    ch.title = "Hourly price profile by year (€/MWh)"
    ch.height, ch.width = 10, 24
    ch.add_data(
        Reference(ws, min_col=2, max_col=len(profile.columns), min_row=4, max_row=last),
        titles_from_data=True,
    )
    ch.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    ws.add_chart(ch, openpyxl.utils.get_column_letter(len(profile.columns) + 2) + "4")

    out = ROOT / "reports" / f"exploratory_analysis{'_demo' if args.demo else ''}.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    log.info("\nWritten %s", out)
    log.info("\n%s", yearly.round(1).to_string(index=False))


if __name__ == "__main__":
    main()
