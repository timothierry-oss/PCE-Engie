"""Downloads OMIE's aggregate supply and demand curves and reduces them to parquet.

    uv run python scripts/02_download_curves.py --every 10
    uv run python scripts/02_download_curves.py --start 2025-10-01 --end 2026-11-12 --every 1

Each day is downloaded (about 4 MB hourly, about 20 MB in quarter-hours), reduced to the steps of the curve
and stored in data/processed/curves/curves_YYYYMMDD.parquet. The raw file is discarded, unless
--keep-raw. If it is already in data/raw/curva_pbc it is used without downloading it again. Days already
processed are skipped, so the script can be run again.
"""

from __future__ import annotations

import argparse
import time
from datetime import date, timedelta
from pathlib import Path

import requests

from pce68.data import versions
from pce68.data.curves import URL, file_name, local_file, parse_curves

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "curva_pbc"
OUT = ROOT / "data" / "processed" / "curves"
MIN_BYTES = 100_000  # an error page weighs much less than a real curve
PAUSE_S = 0.5  # pause between downloads, to be gentle with OMIE's server


def read(day: date, session: requests.Session, keep_raw: bool) -> str:
    path = local_file(RAW, day)
    if path is not None and path.stat().st_size > MIN_BYTES:
        return path.read_bytes().decode("latin-1")
    # version .1 or, if OMIE no longer serves it, the corrected version (pce68.data.versions)
    r, version = versions.download(session, lambda v: URL.format(day=day, version=v), 120)
    if len(r.content) < MIN_BYTES:
        raise ValueError(f"suspiciously small file ({len(r.content)} bytes)")
    if version > 1:
        print(f"{day}: version {version} (.1 no longer exists)")
    if keep_raw:
        RAW.mkdir(parents=True, exist_ok=True)
        (RAW / file_name(day, version)).write_bytes(r.content)
    return r.content.decode("latin-1")


def main() -> None:
    today = date.today()
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=date.fromisoformat, default=today.replace(year=today.year - 6))
    p.add_argument("--end", type=date.fromisoformat, default=today)
    p.add_argument("--every", type=int, default=10, help="1 = every day, 10 = one day in ten")
    p.add_argument("--keep-raw", action="store_true", help="keep the raw files")
    args = p.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    done, failed = 0, []
    day = args.start
    with requests.Session() as s:
        while day <= args.end:
            target = OUT / f"curves_{day:%Y%m%d}.parquet"
            if not target.exists():
                try:
                    curve = parse_curves(read(day, s, args.keep_raw))
                    curve.to_parquet(target, index=False)
                    done += 1
                    print(f"{day}: {len(curve)} steps, {target.stat().st_size / 1e3:.0f} KB")
                    time.sleep(PAUSE_S)
                except Exception as e:  # noqa: BLE001 - reported, the other days go on
                    print(f"{day}: ERROR {e}")
                    failed.append(day)
            day += timedelta(days=args.every)
    print(f"\nDone: {done} new days in {OUT}, {len(failed)} failed.")


if __name__ == "__main__":
    main()
