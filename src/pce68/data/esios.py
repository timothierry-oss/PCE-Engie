"""Market fundamentals from REE's ESIOS API: demand and generation by technology.

    uv run python scripts/07_download_fundamentals.py

Personal token (free, requested from consultasios@ree.es): read from the ESIOS_TOKEN environment variable
or, if it is not set, from the line ESIOS_TOKEN=... of the .env file at the project root.
.env is in .gitignore: the token must never be pushed to GitHub, the repository is public.

Request: GET https://api.esios.ree.es/indicators/{id}?start_date=...&end_date=..., with the x-api-key
header. The answer holds indicator.name and indicator.values: one row per instant (datetime_utc) and per
zone (geo_name).

Assumptions (open to review):

* Zone: if the indicator has several, the peninsular one is used (geo_name containing "pen"); failing
  that, Spain. It is the zone of OMIE's ES/MI curve, Portugal excluded.
* Each instant marks the start of its period. Hourly values are repeated over their four quarter-hours;
  5 or 10 minute values are averaged per quarter-hour.
* One extra day is requested on each side and the series is cut afterwards in UTC: it then does not matter
  whether ESIOS reads the dates in local time or in UTC.
* Requests of at most 30 days (longer ones can time out).
"""

from __future__ import annotations

import os
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ENV = Path(__file__).resolve().parents[3] / ".env"
URL = "https://api.esios.ree.es"
TZ = "Europe/Madrid"
DAYS_PER_REQUEST = 30
ZONES = ("pen", "espana")  # in order of preference, without accents


def token() -> str:
    t = os.environ.get("ESIOS_TOKEN", "").strip()
    if not t and ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "ESIOS_TOKEN":
                t = value.strip().strip("'\"")
    if not t:
        raise SystemExit('Missing token: put ESIOS_TOKEN=... in the .env file or export ESIOS_TOKEN="..."')
    return t


def session():
    import requests

    s = requests.Session()
    s.headers.update({
        "Accept": "application/json; application/vnd.esios-api-v1+json",
        "Content-Type": "application/json",
        "x-api-key": token(),
    })
    return s


def _strip_accents(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()


def search(s, text: str) -> list[tuple[int, str]]:
    """Catalogue indicators whose name contains `text` (ignoring accents and case)."""
    r = s.get(f"{URL}/indicators", timeout=60)
    r.raise_for_status()
    key = _strip_accents(text)
    catalogue = r.json()["indicators"]
    return sorted((int(i["id"]), i["name"]) for i in catalogue if key in _strip_accents(i["name"]))


def _zone(v: pd.DataFrame) -> pd.DataFrame:
    if "geo_name" not in v or v["geo_name"].nunique() <= 1:
        return v
    names = v["geo_name"].map(_strip_accents)
    for key in ZONES:
        chosen = names.str.contains(key)
        if chosen.any():
            return v[chosen]
    raise ValueError(f"no peninsular or Spanish zone among {sorted(v['geo_name'].unique())}")


def to_quarter_hours(v: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Rows (datetime_utc, value) -> mean per quarter-hour over [start, end), UTC index."""
    ts = pd.to_datetime(v["datetime_utc"], utc=True)
    series = v["value"].astype(float).groupby(ts).mean().sort_index()
    grid = pd.date_range(start, end, freq="15min", inclusive="left", name="timestamp_utc")
    step = series.index.to_series().diff().median() if len(series) > 1 else pd.Timedelta(minutes=15)
    if step >= pd.Timedelta(minutes=60):
        return series.reindex(grid, method="ffill", limit=3)
    return series.resample("15min").mean().reindex(grid)


def indicator(s, ident: int, first: date, last: date) -> tuple[str, pd.Series]:
    """Official name and quarter-hour series (UTC) over the local days first..last, both included."""
    start = pd.Timestamp(first).tz_localize(TZ).tz_convert("UTC")
    end = pd.Timestamp(last + timedelta(days=1)).tz_localize(TZ).tz_convert("UTC")
    chunks, name = [], None
    d, stop = first - timedelta(days=1), last + timedelta(days=1)
    while d <= stop:
        h = min(d + timedelta(days=DAYS_PER_REQUEST - 1), stop)
        params = {"start_date": f"{d:%Y-%m-%d}T00:00", "end_date": f"{h:%Y-%m-%d}T23:59"}
        r = s.get(f"{URL}/indicators/{ident}", params=params, timeout=60)
        r.raise_for_status()
        ind = r.json()["indicator"]
        name = ind["name"]
        if ind["values"]:
            chunks.append(pd.DataFrame(ind["values"]))
        d = h + timedelta(days=1)
    if not chunks:
        raise ValueError(f"indicator {ident} returns no values between {first} and {last}")
    v = _zone(pd.concat(chunks, ignore_index=True))
    return name, to_quarter_hours(v, start, end).rename(str(ident))
