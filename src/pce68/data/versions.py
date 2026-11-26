"""Versions of OMIE's daily files (marginalpdbc, curva_pbc).

OMIE publishes each day as NAME_YYYYMMDD.1. When it corrects a day it republishes it as .2, .3, ... and stops
serving the previous version. Checked on 26/11/2026 with HEAD requests: marginalpdbc_20230528 only exists as
.2, marginalpdbc_20251030 as .3 and marginalpdbc_20251127 as .2 (version .1 returns 404).

Assumptions (open to review):

* Version .1 is requested first and, only if it returns 404, the next ones up to MAX_VERSION. If .1 exists,
  later corrections are not looked for: one request per day, as before.
* Any other error (timeout, server error) is raised at once, without trying further versions.
* If a local folder holds several versions of the same day, the highest one is used.
"""

from __future__ import annotations

from pathlib import Path

MAX_VERSION = 5  # highest version tried (highest seen on 26/11/2026: .3)


def download(session, url_for_version, timeout: float):
    """(response, version): the first version, from 1 to MAX_VERSION, that OMIE serves.

    `url_for_version`: function version -> URL. Only a 404 moves on to the next version.
    """
    for v in range(1, MAX_VERSION + 1):
        r = session.get(url_for_version(v), timeout=timeout)
        if r.status_code == 404:
            continue
        r.raise_for_status()
        return r, v
    raise FileNotFoundError(f"OMIE serves no version (1 to {MAX_VERSION}) of {url_for_version(1)}")


def version(path: Path) -> int | None:
    """Version number of NAME_YYYYMMDD.N, or None if the extension is not a number."""
    suffix = Path(path).suffix[1:]
    return int(suffix) if suffix.isdigit() else None


def latest(folder: Path, base: str) -> Path | None:
    """Non-empty file `base`.N in `folder` with the highest N, or None if there is none."""
    candidates = [p for p in Path(folder).glob(f"{base}.*")
                  if version(p) is not None and p.stat().st_size > 0]
    return max(candidates, key=version) if candidates else None
