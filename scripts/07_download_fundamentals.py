"""Downloads the market fundamentals (demand, generation by technology) from ESIOS.

    uv run python scripts/07_download_fundamentals.py           # token read from .env or ESIOS_TOKEN
    uv run python scripts/07_download_fundamentals.py --search "eolica"   # look for identifiers

The indicators (column: ESIOS identifier) and the dates are in config/base.yaml, section fundamentals. For
each one the official name returned by ESIOS is printed: if it does not match the column, the identifier
must be corrected. Output: data/processed/fundamentals.parquet, one row per quarter-hour (timestamp_utc) and
one column per indicator, plus residual_demand (demand - wind - solar_pv) if the three are there. The
assumptions are in pce68.data.esios.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from pce68.data import esios

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    fun = cfg["fundamentals"]
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=date.fromisoformat, default=date.fromisoformat(str(fun["start"])))
    p.add_argument("--end", type=date.fromisoformat, default=date.fromisoformat(str(fun["end"])))
    p.add_argument("--search", metavar="TEXT", help="lists the indicators whose name contains TEXT")
    args = p.parse_args()

    s = esios.session()
    if args.search:
        found = esios.search(s, args.search)
        for ident, name in found:
            print(f"{ident:>6}  {name}")
        print(f"\n{len(found)} indicators with '{args.search}'")
        return

    series, failed = {}, []
    for col, ident in fun["indicators"].items():
        try:
            name, values = esios.indicator(s, int(ident), args.start, args.end)
        except Exception as e:  # noqa: BLE001 - reported, the other indicators go on
            print(f"{col:18s} {ident:>6}: ERROR {e}")
            failed.append(col)
            continue
        series[col] = values
        print(f"{col:18s} {ident:>6}: {name} | {values.notna().sum()}/{len(values)} quarter-hours with data",
              flush=True)
    if not series:
        raise SystemExit("Nothing downloaded")

    df = pd.DataFrame(series)
    if {"demand", "wind", "solar_pv"} <= set(df):
        df["residual_demand"] = df["demand"] - df["wind"] - df["solar_pv"]
    out = ROOT / cfg["data"]["processed_dir"] / "fundamentals.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.reset_index().to_parquet(out, index=False)
    print(f"\n{len(df)} quarter-hours, {len(series)} indicators -> {out.relative_to(ROOT)}")
    if failed:
        print(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
