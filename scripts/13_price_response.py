"""Price response to the batteries, learned from the curves, and its validation against the simulator.

    uv run python scripts/13_price_response.py        # parameters: config/base.yaml, section response
    # sensitivity to the learning period (phase 3.3): learn on one period, validate on another, disjoint one
    uv run python scripts/13_price_response.py --train 2025-10-01:2026-04-30 --test 2026-05-01:2026-11-12

1. For each quarter-hour of the curves (Oct 2025 - Nov 2026) and each level of the fleet's net power, computes
   the EXACT effect on the price (pce68.model.response.response_table). Cached in
   data/processed/response_dp_*.npz: it is the slowest step.
2. Trains g(d, z) only on the periods BEFORE response.validation_start and measures its static error on the
   test ones (does it predict well the effect of d MW on a period it has not seen?).
3. End-to-end test: in the test months, with ONLY the price without batteries p0 and the z variables (not the
   curves), the exact equilibrium LP (pce68.dispatch.equilibrium) schedules the fleet and the prices react
   through g. It is compared with the curve simulator (panel of scripts/08_simulate_grid.py: the truth being
   imitated) and with the previous emulator of scripts/10 (gbm_delta).
4. Retrains on the whole period and stores the model for ENGIE's forecast (script 14).

With --train and --test (two disjoint periods inside response.start/end), steps 2-3 learn on --train and test
on --test, and step 4 keeps the model learned on --train only, saved as
price_response_<suffix>_train<YYYYMMDD_YYYYMMDD>.joblib (script 14 --response). Outputs then go to
reports/response/train<...>_test<...>/.

Outputs (public OMIE/ESIOS data; texts in English) in reports/response/:

    validation_static.csv       error of the effect on the price per power level (test periods)
    validation_end_to_end.csv   per GW: mean price, 2 h spread, revenue (€/MW/day, k€/MW/year), cycles,
                                price error, gap
    validation_gw.png           spread and revenue against the power: simulator, no impact, LP + response,
                                previous emulator
    data/processed/price_response_*.joblib   final model (script 14)
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

from pce68.data.curves import prepare_days
from pce68.dispatch.battery import Battery
from pce68.dispatch.equilibrium import exact_equilibrium, marginal_prices, segments
from pce68.dispatch.lp import plan_lp
from pce68.features.metrics import daily_spread
from pce68.model.impact import TZ, learning_table, parse_periods, period_mask, periods_suffix, z_columns
from pce68.model.response import PriceResponse, response_table
from pce68.units import eur_mw_day_to_keur_mw_year

ROOT = Path(__file__).resolve().parents[1]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
KEY = ["timestamp_utc", "gw"]
EMULATOR = "cv_predictions_20251001_20261112.parquet"  # previous emulator (script 10, Q4 2025 + 2026)


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def response_data(cfg: dict, proc: Path) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """(periods with p0, levels in MW, dp): from the cache or, if missing, from the curves."""
    rs = cfg["response"]
    levels = np.array(rs["levels_gw"], float) * 1000
    suffix = f"{pd.Timestamp(rs['start']):%Y%m%d}_{pd.Timestamp(rs['end']):%Y%m%d}"
    cache = proc / f"response_dp_{suffix}.npz"
    if cache.exists():
        z = np.load(cache)
        if np.array_equal(z["levels"], levels):
            per = pd.DataFrame({"timestamp_utc": pd.to_datetime(z["ts_ns"], unit="ns", utc=True),
                                "resolution_min": z["res"], "p0": z["p0"]})
            assert per["timestamp_utc"].dt.year.min() >= 2025, "cache with wrong dates: delete it"
            return per, levels, z["dp"]
    days = list(pd.date_range(rs["start"], rs["end"]).date)
    t0 = time.perf_counter()
    curves = prepare_days(proc / "curves", days)
    print(f"Curves prepared: {len(curves.periods):,} periods, {time.perf_counter() - t0:.0f} s", flush=True)

    def progress(i, n, d):
        print(f"  level {d / 1000:+g} GW ({i}/{n}), {time.perf_counter() - t0:.0f} s", flush=True)

    p0, dp = response_table(curves, levels, progress=progress)
    per = curves.periods[["timestamp_utc", "resolution_min"]].assign(p0=p0)
    ts_ns = per["timestamp_utc"].dt.tz_convert("UTC").dt.tz_localize(None).astype("datetime64[ns]")
    np.savez(cache, ts_ns=ts_ns.astype("int64").to_numpy(),
             res=per["resolution_min"].to_numpy(), p0=p0, dp=dp, levels=levels)
    return per, levels, dp


def z_table(per: pd.DataFrame, proc: Path, fundamentals: list[str]) -> pd.DataFrame:
    """z variables of each period (same code as the emulator of scripts/10)."""
    fake = per.rename(columns={"p0": "base_price"}).assign(analysed=True)
    fake["day"] = fake["timestamp_utc"].dt.tz_convert(TZ).dt.date
    t = learning_table(fake, pd.read_parquet(proc / "fundamentals.parquet"),
                       pd.read_parquet(proc / "fuels.parquet"), fundamentals)
    assert len(t) == len(per) and (t["timestamp_utc"].to_numpy() == per["timestamp_utc"].to_numpy()).all()
    return t


def simulate_fleet(t: pd.DataFrame, resp: PriceResponse | None, gw: float, bat: Battery, sim: dict,
                   step_mw: float) -> tuple[np.ndarray, np.ndarray, list[float]]:
    """EXACT equilibrium (one LP per month: budget of 1 cycle/day, start and end charge at 50 %).

    Returns the fleet's net power, the price with the fleet and the equilibrium gap of each month.
    With `resp=None` the price does not react: it is the price-taker plan.
    """
    p0, h = t["p0"].to_numpy(float), t["resolution_min"].to_numpy(float) / 60
    d, price, gaps = np.zeros(len(t)), np.empty(len(t)), []
    month = t["month"].to_numpy()
    for m in pd.unique(month):
        idx = np.flatnonzero(month == m)
        cycles = bat.max_cycles_per_year * t["day"].iloc[idx].nunique() / 365
        ev = resp.evaluator(t.iloc[idx]) if resp is not None else (lambda d: np.zeros(len(d)))
        widths, midpoints = segments(gw * 1000, step_mw)
        pc, pdis = marginal_prices(p0[idx], ev, midpoints)
        boundary, pen = float(sim["boundary_charge"]), float(sim["penalty_eur_mwh"])
        d[idx], _ = exact_equilibrium(p0[idx], h[idx], pc, pdis, widths, bat, cycles, boundary, pen)
        price[idx] = p0[idx] + ev(d[idx])
        best = gw * 1000 * plan_lp(price[idx], h[idx], bat, cycles, boundary, pen)[0]
        own = float(-(d[idx] * price[idx] * h[idx]).sum())
        gaps.append((best - own) / best if best > 1e-9 else 0.0)
    return d, price, gaps


def metrics(ts, res_min, price, d, gw: float, battery_hours: float) -> dict:
    """Mean price, daily 2 h spread, revenue (€/MW/day) and cycles/day of a fleet of `gw` GW."""
    h = np.asarray(res_min, float) / 60
    days = pd.Series(ts).dt.tz_convert(TZ).dt.date.nunique()
    sp = daily_spread(pd.DataFrame({"timestamp_utc": ts, "price_es": np.asarray(price),
                                    "resolution_min": np.asarray(res_min)}), battery_hours)
    mw = gw * 1000
    return {"mean_price": float(np.mean(price)), "spread_2h": float(sp.iloc[:, 1].mean()),
            "revenue_eur_mw_day": float(-(np.asarray(d) * np.asarray(price) * h).sum() / mw / days),
            "cycles_per_day": float((np.clip(-np.asarray(d), 0, None) * h).sum()
                                    / (mw * battery_hours) / days)}


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    rs, sim = cfg["response"], cfg["simulation_lp"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", help="learning period START:END, with --test (default: before the test)")
    ap.add_argument("--test", help="test period START:END, disjoint from --train (default: the test months)")
    args = ap.parse_args()
    if (args.train is None) != (args.test is None):
        raise SystemExit("--train and --test go together")
    proc = ROOT / cfg["data"]["processed_dir"]
    folder = ROOT / "reports" / "response"
    bat = Battery(**cfg["battery"])
    fundamentals = list(cfg["model"]["fundamentals"])
    full = {"start": rs["start"], "end": rs["end"]}
    suffix = periods_suffix([full])
    if args.train:
        (train_p,), (test_p,) = parse_periods([args.train]), parse_periods([args.test])
        if train_p["start"] <= test_p["end"] and test_p["start"] <= train_p["end"]:
            raise SystemExit(f"--train {args.train} and --test {args.test} overlap: they must be disjoint")
        for p in (train_p, test_p):
            if p["start"] < pd.Timestamp(rs["start"]).date() or p["end"] > pd.Timestamp(rs["end"]).date():
                raise SystemExit(f"period {p} outside response.start/end ({rs['start']} - {rs['end']})")
        folder = folder / f"train{periods_suffix([train_p])}_test{periods_suffix([test_p])}"
    folder.mkdir(parents=True, exist_ok=True)

    per, levels, dp = response_data(cfg, proc)
    t = z_table(per, proc, fundamentals)
    cols = z_columns(t)
    print(f"{len(t):,} periods, {len(levels)} levels, {len(cols)} z variables", flush=True)

    # --- training on what comes before validation_start (or on --train)
    if args.train:
        train, test = period_mask(t["day"], train_p), period_mask(t["day"], test_p)
    else:
        test = (pd.to_datetime(t["day"]) >= pd.Timestamp(rs["validation_start"])).to_numpy()
        train = ~test
    t0 = time.perf_counter()
    resp = PriceResponse(cols, **rs["gbm"]).fit(t[train].reset_index(drop=True), levels, dp[train])
    print(f"Training ({train.sum():,} training periods, {t['day'][train].min()} - {t['day'][train].max()}): "
          f"{time.perf_counter() - t0:.0f} s", flush=True)

    # --- static error on the test periods
    tp = t[test].reset_index(drop=True)
    ev = resp.evaluator(tp)
    rows = []
    for j, d in enumerate(levels):
        if d == 0:
            continue
        true, pred = dp[test][:, j], ev(np.full(len(tp), d))
        rows.append({"level_gw": d / 1000, "true_mean_eur_mwh": true.mean(),
                     "pred_mean_eur_mwh": pred.mean(), "MAE_model": np.abs(pred - true).mean(),
                     "MAE_no_response": np.abs(true).mean(),
                     "median_abs_err_model": np.median(np.abs(pred - true))})
    static = pd.DataFrame(rows)
    static.to_csv(folder / "validation_static.csv", index=False, float_format="%.3f")
    print("\nStatic error of the effect on the price (test periods, €/MWh):")
    print(static.round(2).to_string(index=False), flush=True)

    # --- end to end against the curve simulator
    panel = pd.concat([pd.read_parquet(f) for f in sorted(proc.glob("panel_bess_*.parquet"))])
    panel = panel[panel["analysed"]].drop_duplicates(KEY)
    emu = pd.read_parquet(proc / EMULATOR)[[*KEY, "p_gbm_delta"]]
    rows = []
    for gw in rs["validation_gw"]:
        t0 = time.perf_counter()
        d, price, gaps = simulate_fleet(tp, resp, float(gw), bat, sim, float(rs["step_gw"]) * 1000)
        # price taker: the same fleet without effect on the price
        d_pt, _, _ = simulate_fleet(tp, None, float(gw), bat, sim, float(rs["step_gw"]) * 1000)
        tr = panel[panel["gw"] == gw].merge(
            pd.DataFrame({"timestamp_utc": tp["timestamp_utc"], "p0": tp["p0"], "d": d, "p_lp": price,
                          "d_pt": d_pt}),
            on="timestamp_utc", how="inner").merge(emu, on=KEY, how="left")
        ts, rm = tr["timestamp_utc"], tr["resolution_min"]
        sources = {
            "simulator": metrics(ts, rm, tr["fleet_price"], tr["fleet_mw"], gw, bat.duration_hours),
            "price_taker": metrics(ts, rm, tr["p0"], tr["d_pt"], gw, bat.duration_hours),
            "lp_response": metrics(ts, rm, tr["p_lp"], tr["d"], gw, bat.duration_hours),
        }
        # the emulator has no schedule of its own: its revenue values the simulator's (as in script 10)
        sources["emulator_gbm_delta"] = metrics(ts, rm, tr["p_gbm_delta"], tr["fleet_mw"], gw,
                                                bat.duration_hours)
        err = {"simulator": 0.0, "price_taker": (tr["p0"] - tr["fleet_price"]).abs().mean(),
               "lp_response": (tr["p_lp"] - tr["fleet_price"]).abs().mean(),
               "emulator_gbm_delta": (tr["p_gbm_delta"] - tr["fleet_price"]).abs().mean()}
        for name, m in sources.items():
            gap = 100 * float(np.max(gaps)) if name == "lp_response" else np.nan
            rows.append({"gw": gw, "source": name, **m, "price_MAE_vs_simulator": err[name],
                         "equilibrium_gap_pct": gap})
        print(f"  {gw} GW done ({time.perf_counter() - t0:.0f} s), largest equilibrium gap "
              f"{100 * max(gaps):.1f} %", flush=True)
    e2e = pd.DataFrame(rows)
    e2e.insert(5, "revenue_keur_mw_year", eur_mw_day_to_keur_mw_year(e2e["revenue_eur_mw_day"]))
    e2e.to_csv(folder / "validation_end_to_end.csv", index=False, float_format="%.3f")
    pd.set_option("display.width", 220)
    print("\nEnd to end, test months:")
    print(e2e.round(2).to_string(index=False), flush=True)

    figure(e2e, folder / "validation_gw.png", f"{tp['day'].min():%d/%m/%Y}–{tp['day'].max():%d/%m/%Y}")

    # --- final model: on the whole period, or the one learned on --train only
    t0 = time.perf_counter()
    if args.train:
        final, kept = resp, train_p
        name = f"price_response_{suffix}_train{periods_suffix([train_p])}.joblib"
    else:
        final, kept = PriceResponse(cols, **rs["gbm"]).fit(t, levels, dp), full
        name = f"price_response_{suffix}.joblib"
    # the response does not depend on the battery duration, but the end-to-end validation above used this one
    joblib.dump({"response": final, "columns": cols, "fundamentals": fundamentals, "period": suffix,
                 "train_start": str(kept["start"]), "train_end": str(kept["end"]),
                 "levels_mw": levels, "validation_duration_h": bat.duration_hours}, proc / name)
    print(f"\nFinal model ({kept['start']} - {kept['end']}) saved ({time.perf_counter() - t0:.0f} s): "
          f"data/processed/{name}")


def figure(e2e: pd.DataFrame, out: Path, period: str) -> None:
    styles = {"simulator": (INK, "-", None, "Simulator (reference)"),
              "price_taker": (GREY, "--", None, "Price taker (prices do not react)"),
              "lp_response": ("#2a78d6", "-", "o", "LP + learned price response"),
              "emulator_gbm_delta": ("#eb6834", "-", "s", "Previous emulator (gbm Δ)")}
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4))
    for ax, col, name in ((axes[0], "spread_2h", "Daily 2 h spread (€/MWh)"),
                          (axes[1], "revenue_eur_mw_day", "Fleet revenue (€/MW/day)")):
        for f, (colour, ls, marker, label) in styles.items():
            s = e2e[e2e["source"] == f]
            ax.plot(s["gw"], s[col], color=colour, linestyle=ls, marker=marker, markersize=5, linewidth=2,
                    label=label)
        ax.set_title(name, loc="left", fontsize=11, color=INK)
        ax.set_xlabel("Installed battery power in Spain (GW)", fontsize=9, color=INK_2)
        style(ax)
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle(f"Held-out months {period}: LP with learned price response vs curve simulator",
                 x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
