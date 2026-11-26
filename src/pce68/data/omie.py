"""Day-ahead marginal prices from OMIE (marginalpdbc files).

Every day OMIE publishes marginalpdbc_YYYYMMDD.1:

    MARGINALPDBC;
    2024;01;01;1;63.33;63.33;
    ...
    *

Columns: year; month; day; period; Portugal price; Spain price (€/MWh).
Periods count from local midnight, starting at 1. Up to 30/09/2025 there are 24
hourly periods (23 or 25 on clock-change days); from 01/10/2025 the day-ahead
market clears in quarter-hours: 96 periods (92 or 100).

The UTC time is obtained by adding durations to local midnight, which is never
ambiguous, so clock changes come out right without special handling.

A day corrected by OMIE is republished as .2, .3, ...: see pce68.data.versions (if
.1 does not exist the next versions are tried; locally the highest version is used).
"""

from __future__ import annotations

import io
import logging
import time
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd

from pce68.data import versions

log = logging.getLogger(__name__)

TZ = "Europe/Madrid"
URL_BASE = "https://www.omie.es/es/file-download?parents=marginalpdbc&filename="
URL = URL_BASE + "marginalpdbc_{day:%Y%m%d}.{version}"
# OMIE only serves recent files day by day; closed years are bundled in a yearly
# zip holding the same marginalpdbc_YYYYMMDD.N files.
URL_YEAR = URL_BASE + "marginalpdbc_{}.zip"


def file_name(day: date, version: int = 1) -> str:
    return f"marginalpdbc_{day:%Y%m%d}.{version}"


def local_file(folder: Path, day: date) -> Path | None:
    """The day's marginalpdbc in `folder`, in its highest version, or None if missing."""
    return versions.latest(folder, f"marginalpdbc_{day:%Y%m%d}")


def parse(text: str) -> pd.DataFrame:
    """Turns a marginalpdbc into rows timestamp_utc, price_es, price_pt, resolution_min."""
    lines = [ln for ln in text.splitlines() if ln[:1].isdigit()]
    if not lines:
        raise ValueError("marginalpdbc file without data")
    df = pd.read_csv(
        io.StringIO("\n".join(lines)),
        sep=";",
        header=None,
        usecols=range(6),
        names=["year", "month", "day", "period", "price_pt", "price_es"],
    )
    if df[["year", "month", "day"]].nunique().max() > 1:
        raise ValueError("a marginalpdbc must hold a single day")

    y, m, d = df.loc[0, ["year", "month", "day"]]
    day = pd.Timestamp(year=int(y), month=int(m), day=int(d))
    start = day.tz_localize(TZ)
    end = (day + pd.Timedelta(days=1)).tz_localize(TZ)  # next local midnight: days of 23, 24 or 25 h
    day_hours = (end.tz_convert("UTC") - start.tz_convert("UTC")) / pd.Timedelta(hours=1)
    n = len(df)
    resolution = 60.0 * day_hours / n
    if resolution not in (15.0, 60.0):
        raise ValueError(f"{y}-{m:02d}-{d:02d}: {n} periods do not fit a {day_hours:g} h day")

    t0 = start.tz_convert("UTC")
    return pd.DataFrame(
        {
            "timestamp_utc": t0 + pd.to_timedelta((df["period"] - 1) * resolution, unit="min"),
            "price_es": df["price_es"].astype(float),
            "price_pt": df["price_pt"].astype(float),
            "resolution_min": int(resolution),
        }
    )


def _download_year(s, year: int, folder: Path) -> int:
    """Downloads the yearly zip and extracts its marginalpdbc files to `folder`. Returns how many."""
    r = s.get(URL_YEAR.format(year), timeout=120)
    r.raise_for_status()
    n = 0
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        for name in z.namelist():
            base = Path(name).name
            if base.startswith("marginalpdbc_") and versions.version(Path(base)) is not None:
                (folder / base).write_bytes(z.read(name))
                n += 1
    return n


def download(days: list[date], folder: Path, pause_s: float = 0.2) -> list[date]:
    """Downloads the files missing from `folder`. Returns the days that failed.

    First tries the daily file (.1 or, if it no longer exists, the corrected version:
    pce68.data.versions); if OMIE no longer serves it on its own (old years), tries
    the yearly zip of that year once.
    """
    import requests

    folder.mkdir(parents=True, exist_ok=True)
    failed = []
    years_tried: set[int] = set()
    with requests.Session() as s:
        for day in days:
            if local_file(folder, day) is not None:
                continue
            try:
                r, version = versions.download(s, lambda v, day=day: URL.format(day=day, version=v), 30)
                parse(r.text)  # never save an error page under a valid file name
                (folder / file_name(day, version)).write_text(r.text, encoding="latin-1")
                if version > 1:
                    log.info("%s: version %d (.1 no longer exists)", day, version)
                time.sleep(pause_s)
                continue
            except Exception as e:  # noqa: BLE001 - reported, the other days go on
                error = e
            if day.year not in years_tried:
                years_tried.add(day.year)
                try:
                    n = _download_year(s, day.year, folder)
                    log.info("%d: yearly zip with %d days", day.year, n)
                except Exception as e:  # noqa: BLE001
                    log.warning("%d: no yearly zip either (%s)", day.year, e)
                if local_file(folder, day) is not None:
                    continue
            log.warning("%s: %s", day, error)
            failed.append(day)
    return failed


def consolidate(folder: Path) -> pd.DataFrame:
    """Joins every marginalpdbc in `folder` (for each day, the highest version) into a sorted series."""
    by_day: dict[str, Path] = {}
    for f in folder.glob("marginalpdbc_*.*"):
        v = versions.version(f)
        if v is not None and (f.stem not in by_day or v > versions.version(by_day[f.stem])):
            by_day[f.stem] = f
    frames = [parse(by_day[k].read_text(encoding="latin-1")) for k in sorted(by_day)]
    if not frames:
        raise FileNotFoundError(f"no marginalpdbc files in {folder}")
    df = pd.concat(frames, ignore_index=True)
    return df.drop_duplicates("timestamp_utc", keep="last").sort_values("timestamp_utc", ignore_index=True)
