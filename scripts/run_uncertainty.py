"""Runs the uncertainty grid of phase 5: scripts/14_lp_forecast.py once per variant (config uncertainty).

    uv run python scripts/run_uncertainty.py --years 2027        # quick test, all variants on 2027 only
    uv run python scripts/run_uncertainty.py                     # the full grid (~3.5 h, see fiches/16)
    uv run python scripts/run_uncertainty.py --jobs 2            # two at a time (2 h 19 min, 30/11/2026)
    uv run python scripts/run_uncertainty.py --dry-run           # what would run, and what is already done
    uv run python scripts/run_uncertainty.py --only b-none_a1_2h_month b-estimated_a1_2h_month

Variants: every combination of config uncertainty.factors (embedded storage x damping x duration x horizon,
24 by default), on the constant GW grid of config forecast.gw. Each goes to its own folder,
<uncertainty.runs>/<name> (e.g. data/processed/forecast_lp/uncertainty/b-estimated_a0.75_4h_day), or
<uncertainty.runs>_y<years>/<name> with --years, so that a test never mixes with the full run.

Resuming: a variant that finished writes done.json in its folder (factors, years, duration, end time); it is
skipped next time, so the grid can be restarted after a power cut or a closed lid. A variant that failed or
was interrupted has no done.json and runs again. One log per variant in <uncertainty.logs>/<name>.log
(the last run of that variant).

CONFIDENTIAL: every output derives from the ENGIE forecast and stays in data/ (ignored by git).
For a night run: plug the Mac in, keep the lid open, and prevent sleep with caffeinate (README, fiches/16).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import yaml

from pce68.uncertainty import DONE, command, is_done, runs_folder, variants

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "14_lp_forecast.py"


def git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run_one(v: dict, folder: Path, logs: Path, years: list[int] | None) -> tuple[str, bool, float]:
    """Runs one variant, logs everything, writes done.json on success. Returns (name, ok, seconds)."""
    out = folder / v["name"]
    suffix = "_y" + "-".join(map(str, sorted(years))) if years else ""
    log = logs / f"{v['name']}{suffix}.log"
    args = [sys.executable, *command(SCRIPT, v, out, years)]
    t0 = time.perf_counter()
    print(f"[{datetime.now():%H:%M:%S}] start {v['name']}", flush=True)
    with log.open("w", encoding="utf-8") as f:
        f.write(f"# {datetime.now():%Y-%m-%d %H:%M:%S}  {' '.join(args)}\n")
        f.flush()
        code = subprocess.run(args, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT).returncode
        seconds = time.perf_counter() - t0
        f.write(f"# exit code {code} after {seconds:.0f} s\n")
    ok = code == 0
    if ok:
        done = {"variant": v["name"], "factors": {k: v[k] for k in v if k != "name"},
                "years": sorted(years) if years else None, "seconds": round(seconds, 1),
                "finished": datetime.now().isoformat(timespec="seconds"), "commit": git_commit(),
                "command": " ".join(args[1:])}
        (out / DONE).write_text(json.dumps(done, indent=2), encoding="utf-8")
    status = "done" if ok else f"FAILED (exit {code}, see {log.relative_to(ROOT)})"
    print(f"[{datetime.now():%H:%M:%S}] {status}: {v['name']} in {seconds / 60:.1f} min", flush=True)
    return v["name"], ok, seconds


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))["uncertainty"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", help="only these years (a test; separate folder)")
    ap.add_argument("--jobs", type=int, default=1, help="variants run at the same time (default 1)")
    ap.add_argument("--only", nargs="+", help="only these variant names")
    ap.add_argument("--dry-run", action="store_true", help="list what would run, run nothing")
    args = ap.parse_args()

    grid = variants(cfg["factors"])
    if args.only:
        unknown = set(args.only) - {v["name"] for v in grid}
        if unknown:
            raise SystemExit(f"unknown variants {sorted(unknown)}; known: {[v['name'] for v in grid]}")
        grid = [v for v in grid if v["name"] in args.only]
    folder = runs_folder(ROOT / cfg["runs"], args.years)
    logs = ROOT / cfg["logs"]
    todo = [v for v in grid if not is_done(folder / v["name"], args.years)]
    print(f"{len(grid)} variants, {len(grid) - len(todo)} already done, {len(todo)} to run, "
          f"{args.jobs} at a time -> {folder.relative_to(ROOT)}/")
    for v in grid:
        print(f"  {'todo' if v in todo else 'done'}  {v['name']}")
    if args.dry_run or not todo:
        return
    folder.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        results = list(pool.map(lambda v: run_one(v, folder, logs, args.years), todo))
    failed = [name for name, ok, _ in results if not ok]
    print(f"\nFinished in {(time.perf_counter() - t0) / 60:.1f} min: {len(results) - len(failed)} done, "
          f"{len(failed)} failed{': ' + ', '.join(failed) if failed else ''}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
