"""Panel p^X for a grid of battery fleets (stage 1 of the BESS-cannibalization document).

    uv run python scripts/08_simulate_grid.py                  # parameters: config/base.yaml, grid
    uv run python scripts/08_simulate_grid.py --start 2025-10-01 --end 2025-12-31
    uv run python scripts/08_simulate_grid.py --from-panel     # summary and figures, no simulation

A single LP simulation of the largest fleet of the grid (pce68.dispatch.lp, same assumptions as
scripts/06_simulate_lp.py), with a "snapshot" of the state at each power: since tranches are not
re-optimised, the X GW snapshot is exactly the X GW fleet simulated on its own.

Outputs (YYYYMMDD = first and last day):

    data/processed/panel_bess_*.parquet  one row per (quarter-hour, gw): base_price (p0), fleet_price (p^X),
                                         fleet_mw, stored_mwh, analysed,
                                         y = p^X / p0 (NaN if |p0| < ratio_threshold_eur_mwh)
    reports/grid/summary_gw_*.csv        per power: revenue (€/MW/day, k€/MW/year), mean price, 2 h spread,
                                         mean y
    reports/grid/grid_*.png              revenue per MW and 2 h spread against the power
    reports/grid/ratio_by_hour_*.png     mean y by hour of the day, one line per power
    reports/grid/summary_gw_by_month_*.csv   the same per month (the effect varies a lot along the year)
    reports/grid/summary_gw_by_season_*.csv  the same per meteorological season (DJF, MAM, JJA, SON)
    reports/grid/grid_by_month_*.png         revenue per MW by month, one line per power

The days at the edges (simulation_lp.boundary_days_dropped) get analysed = False and do not count in the
summary. Texts of figures and CSV in English, like the deliverable.
"""

from __future__ import annotations

import argparse
import time
from datetime import date, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

from pce68.data.curves import prepare_days
from pce68.dispatch.battery import Battery
from pce68.dispatch.lp import dispatch_lp
from pce68.features.metrics import daily_spread, fleet_metrics_by, season
from pce68.units import eur_mw_day_to_keur_mw_year

ROOT = Path(__file__).resolve().parents[1]
TZ = "Europe/Madrid"
BLUE = "#2a78d6"
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
# sequential blue ramp (light -> dark) to order the powers
RAMP = ["#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95",
        "#104281", "#0d366b"]


def ratio(base: np.ndarray, fleet_price: np.ndarray, threshold: float) -> np.ndarray:
    """y = p^X / p0 where p0 != 0 and |p0| >= threshold; NaN elsewhere."""
    base, fleet_price = np.asarray(base, float), np.asarray(fleet_price, float)
    defined = (base != 0) & (np.abs(base) >= threshold)
    return np.divide(fleet_price, base, out=np.full(len(base), np.nan), where=defined)


def simulate(grid: dict, sim: dict, bat: Battery, all_days: list,
             analysed: list) -> tuple[pd.DataFrame, float]:
    """Runs the LP of the largest fleet with snapshots; returns the long panel and the price-taker revenue."""
    gws = sorted(float(g) for g in grid["gw"])
    step = float(sim["step_mw"])
    cycles = bat.max_cycles_per_year * len(all_days) / 365
    t0 = time.perf_counter()
    curves = prepare_days(ROOT / "data" / "processed" / "curves", all_days)
    base = curves.prices()
    print(f"Curves prepared: {len(curves.periods)} periods, {time.perf_counter() - t0:.0f} s")
    t0 = time.perf_counter()
    r = dispatch_lp(curves, gws[-1] * 1000, bat, step, cycles, float(sim["boundary_charge"]),
                    float(sim["penalty_eur_mwh"]), snapshots_mw=[g * 1000 for g in gws])
    print(f"Simulation: {len(r.attrs['tranches'])} tranches, {time.perf_counter() - t0:.0f} s")

    per = r[["timestamp_utc", "resolution_min"]].copy()
    per.attrs = {}  # do not carry the snapshots and plans of r into every part of the panel
    per["day"] = per["timestamp_utc"].dt.tz_convert(TZ).dt.date
    per["analysed"] = per["day"].isin(set(analysed))
    per["base_price"] = base
    threshold = float(grid["ratio_threshold_eur_mwh"])
    parts = []
    for g in gws:
        f = r.attrs["snapshots"][g * 1000]
        pX = f["price_eur_mwh"].to_numpy(float)
        y = ratio(base, pX, threshold)
        parts.append(per.assign(gw=g, fleet_price=pX, fleet_mw=f["delta_mw"].to_numpy(float),
                                stored_mwh=f["stored_mwh"].to_numpy(float), y=y))
    panel = pd.concat(parts, ignore_index=True)

    h = per["resolution_min"].to_numpy(float) / 60
    window = per["analysed"].to_numpy()
    price_taker = float(-(r.attrs["plans"][0] * base * h)[window].sum()) / len(analysed)
    return panel, price_taker


def summary(panel: pd.DataFrame, bat: Battery, price_taker: float) -> pd.DataFrame:
    """One row per power (and the no-fleet reference), over the analysed days."""
    a = panel[panel["analysed"]]
    rows = []
    base0 = a[a["gw"] == a["gw"].min()]
    sp0 = daily_spread(base0.rename(columns={"base_price": "price_es"}), bat.duration_hours)
    rows.append({"gw": 0.0, "revenue_eur_mw": np.nan, "revenue_eur_mw_day": price_taker,
                 "mean_price": base0["base_price"].mean(), "spread_2h": sp0.iloc[:, 1].mean(),
                 "cycles_per_day": np.nan, "mean_y": 1.0, "median_y": 1.0, "share_y_defined": np.nan})
    for g, s in a.groupby("gw"):
        h = s["resolution_min"].to_numpy(float) / 60
        mw = g * 1000
        revenue = float(-(s["fleet_mw"] * s["fleet_price"] * h).sum())
        days = s["day"].nunique()
        sp = daily_spread(s.rename(columns={"fleet_price": "price_es"}), bat.duration_hours)
        discharged = float((np.clip(-s["fleet_mw"].to_numpy(), 0, None) * h).sum())
        rows.append({
            "gw": g, "revenue_eur_mw": revenue / mw, "revenue_eur_mw_day": revenue / mw / days,
            "mean_price": s["fleet_price"].mean(), "spread_2h": sp.iloc[:, 1].mean(),
            "cycles_per_day": discharged / (mw * bat.duration_hours) / days,
            "mean_y": s["y"].mean(), "median_y": s["y"].median(), "share_y_defined": s["y"].notna().mean(),
        })
    res = pd.DataFrame(rows)
    res.insert(3, "revenue_keur_mw_year", eur_mw_day_to_keur_mw_year(res["revenue_eur_mw_day"]))
    return res


def summary_by(panel: pd.DataFrame, bat: Battery, key: str) -> pd.DataFrame:
    """Per power and month (key="month") or season (key="season"), over the analysed days.

    revenue_vs_smallest_fleet_pct compares each power with the smallest one of the grid in the same group.
    """
    a = panel[panel["analysed"]]
    local = a["timestamp_utc"].dt.tz_convert(TZ)
    a = a.assign(month=local.dt.strftime("%Y-%m"), season=season(local.dt.month), installed_mw=a["gw"] * 1000)
    r = fleet_metrics_by(a, ["gw", key], bat.duration_hours)
    r["revenue_keur_mw_year"] = eur_mw_day_to_keur_mw_year(r["revenue_eur_mw_day"])
    smallest = r[r["gw"] == r["gw"].min()].set_index(key)["revenue_eur_mw_day"]
    r["revenue_vs_smallest_fleet_pct"] = 100 * (r["revenue_eur_mw_day"] / r[key].map(smallest) - 1)
    return r


def by_month_figure(by_month: pd.DataFrame, title: str, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.5))
    gws = sorted(by_month["gw"].unique())
    for g, colour in zip(gws, RAMP[len(RAMP) - len(gws):], strict=True):
        s = by_month[by_month["gw"] == g]
        ax.plot(s["month"], s["revenue_eur_mw_day"], color=colour, marker="o", markersize=3, linewidth=1.8,
                label=f"{g:g} GW")
    ax.set_title(f"Battery revenue per MW by month (€/MW/day), {title}", loc="left", fontsize=11, color=INK)
    ax.tick_params(axis="x", rotation=45)
    ax.legend(frameon=False, fontsize=8, loc="center left", bbox_to_anchor=(1.01, 0.5), title="Battery fleet",
              title_fontsize=8)
    style(ax)
    fig.tight_layout()
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def grid_figure(res: pd.DataFrame, title: str, out: Path) -> None:
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
    for ax, col, name in ((a1, "revenue_eur_mw_day", "Battery revenue (€/MW/day)"),
                          (a2, "spread_2h", "Mean daily 2 h spread (€/MWh)")):
        ax.plot(res["gw"], res[col], color=BLUE, linewidth=2, marker="o", markersize=7,
                markeredgecolor="white", markeredgewidth=1.5)
        for x, v in zip(res["gw"].iloc[[0, -1]], res[col].iloc[[0, -1]], strict=True):
            ax.annotate(f"{v:.0f}", (x, v), textcoords="offset points", xytext=(9, 4), ha="left",
                        fontsize=9, color=INK)
        ax.set_ylim(0, res[col].max() * 1.12)
        ax.set_title(name, loc="left", fontsize=11, color=INK)
        ax.set_xlabel("Installed battery power in Spain (GW)", fontsize=9, color=INK_2)
        style(ax)
    a1.text(0, -0.2, "0 GW: one price-taking MW on historical prices", transform=a1.transAxes,
            fontsize=8, color=INK_2)
    fig.suptitle(f"Spread cannibalisation, LP-dispatched 2 h fleet, {title}", x=0.01, ha="left",
                 fontsize=12, color=INK)
    fig.tight_layout()
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def ratio_by_hour_figure(panel: pd.DataFrame, title: str, out: Path) -> None:
    a = panel[panel["analysed"]].copy()
    a["hour"] = a["timestamp_utc"].dt.tz_convert(TZ).dt.hour
    m = a.groupby(["gw", "hour"])["y"].mean().unstack(0)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    if len(m.columns) > len(RAMP):
        raise ValueError(f"at most {len(RAMP)} powers in the figure by hour")
    for col, colour in zip(m.columns, RAMP[len(RAMP) - len(m.columns):], strict=True):
        ax.plot(m.index, m[col], color=colour, linewidth=2, label=f"{col:g} GW")
    ax.axhline(1, color=GREY, linewidth=1)
    ax.set_xticks(range(0, 24, 3))
    ax.set_xlabel("Hour of day (local time)", fontsize=9, color=INK_2)
    ax.set_title(f"Mean price impact factor y = p^X / p0 by hour, {title}", loc="left", fontsize=11,
                 color=INK)
    ax.legend(frameon=False, fontsize=8, ncol=1, loc="center left", bbox_to_anchor=(1.01, 0.5),
              title="Battery fleet", title_fontsize=8)
    style(ax)
    fig.tight_layout()
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    grid, sim = cfg["grid"], cfg["simulation_lp"]
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=date.fromisoformat, default=date.fromisoformat(str(grid["start"])))
    p.add_argument("--end", type=date.fromisoformat, default=date.fromisoformat(str(grid["end"])))
    p.add_argument("--from-panel", action="store_true", help="do not simulate: use the stored panel")
    args = p.parse_args()
    bat = Battery(**cfg["battery"])
    all_days = [args.start + timedelta(days=i) for i in range((args.end - args.start).days + 1)]
    k = int(sim["boundary_days_dropped"])
    analysed = all_days[k:len(all_days) - k]

    suffix = f"{args.start:%Y%m%d}_{args.end:%Y%m%d}"
    panel_path = ROOT / cfg["data"]["processed_dir"] / f"panel_bess_{suffix}.parquet"
    folder = ROOT / "reports" / "grid"
    folder.mkdir(parents=True, exist_ok=True)
    if args.from_panel:
        panel = pd.read_parquet(panel_path)
        panel["day"] = pd.to_datetime(panel["day"]).dt.date
        # the threshold may have changed in the config: y is recomputed and stored
        panel["y"] = ratio(panel["base_price"], panel["fleet_price"], float(grid["ratio_threshold_eur_mwh"]))
        panel.to_parquet(panel_path, index=False)
        price_taker = float(pd.read_csv(folder / f"summary_gw_{suffix}.csv").iloc[0]["revenue_eur_mw_day"])
    else:
        panel, price_taker = simulate(grid, sim, bat, all_days, analysed)
        panel.to_parquet(panel_path, index=False)

    res = summary(panel, bat, price_taker)
    res.to_csv(folder / f"summary_gw_{suffix}.csv", index=False, float_format="%.4f")
    title = f"{analysed[0]:%d/%m/%Y}–{analysed[-1]:%d/%m/%Y}"
    grid_figure(res, title, folder / f"grid_{suffix}.png")
    ratio_by_hour_figure(panel, title, folder / f"ratio_by_hour_{suffix}.png")
    by_month = summary_by(panel, bat, "month")
    by_month.to_csv(folder / f"summary_gw_by_month_{suffix}.csv", index=False, float_format="%.3f")
    summary_by(panel, bat, "season").to_csv(folder / f"summary_gw_by_season_{suffix}.csv", index=False,
                                            float_format="%.3f")
    by_month_figure(by_month, title, folder / f"grid_by_month_{suffix}.png")

    pd.set_option("display.width", 200)
    print(res.round(3).to_string(index=False))
    print(f"\nPanel: {len(panel)} rows -> {panel_path.relative_to(ROOT)}; summary and figures in "
          f"{folder.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
