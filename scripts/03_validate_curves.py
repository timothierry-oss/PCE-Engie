"""Checks how the curves are read: where they cross must be the price OMIE published.

    uv run python scripts/03_validate_curves.py --day 2025-05-15
    uv run python scripts/03_validate_curves.py --day 2024-01-17 2026-09-13 \
        --csv reports/validation/curve_validation.csv

For each period of the day, compares the price where supply and demand cross with the price of
data/raw/omie/marginalpdbc_YYYYMMDD.N. It is done with the three ways of handling complex bids of
pce68.data.curves.prices: their matched volume (default), every offered volume, or without them. In the
periods where Spain and Portugal cleared at different prices the ES curve is used (see pce68.data.curves);
the summary is given for the whole day and for the periods without market splitting.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import pandas as pd

from pce68.data import omie
from pce68.data.curves import local_file, parse_curves, prices

ROOT = Path(__file__).resolve().parents[1]
EXACT_EUR_MWH = 0.01  # a period counts as exactly reproduced below this |difference|
MODES = (("matched", "diff"), ("offered", "diff_offered"), ("excluded", "diff_excluded"))


def load_curves(day: date) -> pd.DataFrame:
    raw = local_file(ROOT / "data" / "raw" / "curva_pbc", day)
    processed = ROOT / "data" / "processed" / "curves" / f"curves_{day:%Y%m%d}.parquet"
    if raw is not None:
        return parse_curves(raw.read_bytes().decode("latin-1"))
    if processed.exists():
        return pd.read_parquet(processed)
    raise SystemExit(f"No curves for {day}: download them with scripts/02_download_curves.py")


def compare(day: date) -> pd.DataFrame:
    """Published price and crossing of the curves in each period of `day`, with the three modes."""
    omie_path = omie.local_file(ROOT / "data" / "raw" / "omie", day)
    if omie_path is None:
        raise SystemExit(f"The marginalpdbc of {day} is missing: run scripts/01_download_omie.py first")
    published = omie.parse(omie_path.read_text(encoding="latin-1"))
    published = published[["timestamp_utc", "price_es", "price_pt"]]

    curves = load_curves(day)
    t = published
    for mode, diff in MODES:
        col = diff.replace("diff", "clearing")
        clearing = prices(curves, complex_bids=mode).rename(columns={"price_eur_mwh": col})
        t = t.merge(clearing, on="timestamp_utc")
        t[diff] = t[col] - t["price_es"]
    t["single_market"] = t["price_es"] == t["price_pt"]
    t.insert(0, "hour", t["timestamp_utc"].dt.tz_convert(omie.TZ).dt.strftime("%H:%M"))
    return t


def summary(day: date, t: pd.DataFrame) -> dict:
    """One row per day: resolution, periods and, per mode, max |diff|, median and periods within 0.01."""
    row = {"day": day, "resolution_min": int(t["resolution_min"].iloc[0]) if "resolution_min" in t
           else 24 * 60 // len(t), "periods": len(t), "split_periods": int((~t["single_market"]).sum())}
    for mode, diff in MODES:
        d = t[diff].abs()
        row[f"max_{mode}"] = d.max()
        row[f"median_{mode}"] = d.median()
        row[f"exact_{mode}"] = int((d < EXACT_EUR_MWH).sum())
        row[f"p95_{mode}"] = d.quantile(0.95)
    return row


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--day", type=date.fromisoformat, nargs="+", default=[date(2025, 5, 15)],
                   help="one or several days; with several only the summary per day is printed")
    p.add_argument("--csv", type=Path, help="stores the summary per day in this CSV")
    args = p.parse_args()

    if len(args.day) > 1 or args.csv:
        rows = []
        for day in args.day:
            try:
                rows.append(summary(day, compare(day)))
            except SystemExit as e:
                print(f"{day}: {e}")
        r = pd.DataFrame(rows)
        pd.set_option("display.width", 250)
        cols = ["day", "periods", "split_periods"] + [f"{m}_{mode}" for mode in ("matched", "excluded")
                                                      for m in ("max", "p95", "median", "exact")]
        print(r[cols].round(2).to_string(index=False))
        if args.csv:
            args.csv.parent.mkdir(parents=True, exist_ok=True)
            r.to_csv(args.csv, index=False, float_format="%.3f")
            print(f"\nSaved to {args.csv}")
        return

    day = args.day[0]
    t = compare(day)
    pd.set_option("display.width", 200)
    print(t.drop(columns="timestamp_utc").round(2).to_string(index=False))

    print(f"\n{day}: {len(t)} periods, {t['single_market'].sum()} without Spain-Portugal splitting")
    groups = (("all", t), ("no splitting", t[t["single_market"]]), ("splitting", t[~t["single_market"]]))
    for group, sub in groups:
        for _, diff in MODES:
            d = sub[diff].abs()
            if len(d):
                print(f"  {group:15s} {diff:15s} median |diff| = {d.median():.3f} €/MWh, "
                      f"max = {d.max():.2f}, within {EXACT_EUR_MWH}: {(d < EXACT_EUR_MWH).sum()}/{len(d)}")


if __name__ == "__main__":
    main()
