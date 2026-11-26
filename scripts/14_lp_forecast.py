"""Battery LP in equilibrium with the price response, applied to ENGIE's forecast.

    uv run python scripts/14_lp_forecast.py                    # the whole forecast (a few minutes)
    uv run python scripts/14_lp_forecast.py --years 2027 2028  # only some years (quick test)

Combines the two pieces of scripts/13_price_response.py: the LP (energy, power and cycles respected by
construction) decides the fleet's schedule and the price response, learned from OMIE's curves, says how much
the price moves with that schedule (pce68.dispatch.equilibrium.exact_equilibrium). One LP per month and per
power X (constant over the whole period), with ENGIE's hourly forecast as the price without batteries p0.
Column mapping and assumptions: header of pce68.model.forecast.

CONFIDENTIAL ENGIE DATA: everything goes to data/processed/forecast_lp/ (ignored by git), never to reports/.
Outputs (texts in English):

    forecast_lp.parquet      per hour: p_engie and, per GW, the price with batteries and the fleet's net power
    annual_summary.csv       per year and GW: price, 2 h spread, price-taker revenue and equilibrium revenue,
                             cycles, gap; and the previous model (gbm_delta, script 12) if it exists
    monthly_diagnostics.csv  equilibrium gap of each LP
    coverage.csv             % of hours outside the training domain, per year
    lp_forecast.xlsx         summary and coverage
    lp_spread_revenue.png    spread and revenue per year
    lp_profile.png           mean price by hour of the day in two years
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
from openpyxl import Workbook

from pce68.dispatch.battery import Battery
from pce68.dispatch.equilibrium import exact_equilibrium, marginal_prices
from pce68.dispatch.lp import plan_lp
from pce68.excel import F_NOTE, F_TITLE
from pce68.excel import table as excel_table
from pce68.features.metrics import daily_spread
from pce68.model.forecast import (
    REAL_VARIABLES,
    TZ,
    coverage,
    fixed_assumptions,
    read_forecast,
    to_hourly,
    to_hours,
    to_quarter_hours,
    training_reference,
)
from pce68.model.impact import variables

ROOT = Path(__file__).resolve().parents[1]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
BLUES = {5: "#8ab6ea", 10: "#4b8fdd", 17: "#1f5fae"}  # magnitude (GW): a single hue, light -> dark
ORANGE = "#eb6834"
PROFILE_YEARS = (2028, 2035)
PROGRESS_EVERY_MONTHS = 12


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def yearly_spread(ts: pd.Series, price, hours: float) -> pd.Series:
    """Mean daily spread of each local year (hourly prices)."""
    d = daily_spread(pd.DataFrame({"timestamp_utc": ts, "price_es": np.asarray(price),
                                   "resolution_min": 60}), hours)
    return d.groupby(pd.to_datetime(d["local_day"]).dt.year)[d.columns[1]].mean()


def run(z: pd.DataFrame, resp, gws: list[int], step_mw: float, bat: Battery, sim: dict):
    """One equilibrium LP per month and GW: (net power, price, monthly gaps, price-taker plan)."""
    p0, h = z["p0"].to_numpy(float), np.ones(len(z))
    local = z["timestamp_utc"].dt.tz_convert(TZ)
    month, day = local.dt.strftime("%Y-%m").to_numpy(), local.dt.date.to_numpy()
    kmax = int(round(max(gws) * 1000 / step_mw))
    midpoints = (np.arange(kmax) + 0.5) * step_mw
    d = {g: np.zeros(len(z)) for g in gws}
    price = {g: np.empty(len(z)) for g in gws}
    pt = np.zeros(len(z))  # plan of 1 MW price taker at p0 (margin per month, spread over the month)
    rows = []
    boundary, pen = float(sim["boundary_charge"]), float(sim["penalty_eur_mwh"])
    months = list(pd.unique(month))
    t0 = time.perf_counter()
    for k, m in enumerate(months, 1):
        idx = np.flatnonzero(month == m)
        ndays = len(set(day[idx]))
        cycles = bat.max_cycles_per_year * ndays / 365
        ev = resp.evaluator(z.iloc[idx])
        pc_all, pd_all = marginal_prices(p0[idx], ev, midpoints)
        margin_pt, profile_pt, _ = plan_lp(p0[idx], h[idx], bat, cycles, boundary, pen)
        pt[idx] = profile_pt
        for g in gws:
            J = int(round(g * 1000 / step_mw))
            widths = np.full(J, step_mw)
            d[g][idx], _ = exact_equilibrium(p0[idx], h[idx], pc_all[:, :J], pd_all[:, :J], widths, bat,
                                             cycles, boundary, pen)
            price[g][idx] = p0[idx] + ev(d[g][idx])
            best = g * 1000 * plan_lp(price[g][idx], h[idx], bat, cycles, boundary, pen)[0]
            own = float(-(d[g][idx] * price[g][idx] * h[idx]).sum())
            rows.append({"month": m, "gw": g, "equilibrium_gap_pct": 100 * (best - own) / best
                         if best > 1e-9 else 0.0})
        if k % PROGRESS_EVERY_MONTHS == 0 or k == len(months):
            print(f"  {k}/{len(months)} months, {time.perf_counter() - t0:.0f} s", flush=True)
    return d, price, pd.DataFrame(rows), pt


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    fc, rs, sim = cfg["forecast"], cfg["response"], cfg["simulation_lp"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", help="only these years (default: all)")
    args = ap.parse_args()
    proc = ROOT / cfg["data"]["processed_dir"]
    out = ROOT / "data" / "processed" / "forecast_lp"
    out.mkdir(parents=True, exist_ok=True)
    bat = Battery(**cfg["battery"])
    gws = [int(g) for g in fc["gw"]]
    step_mw = float(rs["step_gw"]) * 1000

    package = joblib.load(proc / f"price_response_{fc['response_model']}.joblib")
    resp, fundamentals = package["response"], package["fundamentals"]
    start = pd.Timestamp(fc["response_model"][:8], tz="UTC")
    gas, co2, pumping = fixed_assumptions(proc, start, fc["assumptions"])
    print(f"Fixed assumptions: gas {gas:.1f} €/MWh, CO2 {co2:.1f} €/t, pumping consumption {pumping:.0f} MW")

    raw, warnings = read_forecast(ROOT / fc["file"])
    for w in warnings:
        print("  repaired value:", w)
    if args.years:
        raw = raw[raw["FechaLocal"].dt.year.isin(args.years)].reset_index(drop=True)
    h = to_hourly(raw, gas, co2, pumping)
    z = variables(h.rename(columns={"p_engie": "p0"}), fundamentals)
    missing = set(package["columns"]) - set(z.columns)
    if missing:
        raise SystemExit(f"variables missing for the response: {sorted(missing)}")
    print(f"Forecast: {len(z):,} hours, GW = {gws}, tranches of {step_mw:.0f} MW", flush=True)

    d, price, diag, pt = run(z, resp, gws, step_mw, bat, sim)

    hourly = pd.DataFrame({"timestamp_utc": z["timestamp_utc"], "p_engie": z["p0"]})
    for g in gws:
        hourly[f"lp_{g}GW"], hourly[f"net_charge_mw_{g}GW"] = price[g], d[g]
    hourly.to_parquet(out / "forecast_lp.parquet", index=False)
    diag.to_csv(out / "monthly_diagnostics.csv", index=False, float_format="%.2f")

    # previous model (script 12), if computed for the same years
    previous = out.parent / "forecast_adjusted" / "forecast_adjusted.parquet"
    comp = hourly[["timestamp_utc"]].merge(pd.read_parquet(previous), on="timestamp_utc", how="left") \
        if previous.exists() else None

    local = hourly["timestamp_utc"].dt.tz_convert(TZ)
    year = local.dt.year
    sp0 = yearly_spread(hourly["timestamp_utc"], hourly["p_engie"], bat.duration_hours)
    rows = []
    for g in gws:
        sp = yearly_spread(hourly["timestamp_utc"], hourly[f"lp_{g}GW"], bat.duration_hours)
        sp_prev = (yearly_spread(hourly["timestamp_utc"], comp[f"gbm_delta_{g}GW"], bat.duration_hours)
                   if comp is not None and f"gbm_delta_{g}GW" in comp else None)
        for a in sorted(year.unique()):
            m = (year == a).to_numpy()
            days = local[m].dt.date.nunique()
            revenue = float(-(d[g][m] * price[g][m]).sum()) / (g * 1000) / days
            revenue_pt = float(-(pt[m] * hourly.loc[m, "p_engie"].to_numpy()).sum()) / days
            months_a = local[m].dt.strftime("%Y-%m").unique()
            row = {"year": a, "gw": g, "price_E": hourly.loc[m, "p_engie"].mean(),
                   "price_lp": hourly.loc[m, f"lp_{g}GW"].mean(), "spread_E": sp0[a], "spread_lp": sp[a],
                   "revenue_price_taker": revenue_pt, "revenue_equilibrium": revenue,
                   "cycles_per_day": float(np.clip(-d[g][m], 0, None).sum() / (g * 1000 * bat.duration_hours)
                                           / days),
                   "equilibrium_gap_pct_max": float(diag[(diag["gw"] == g) & diag["month"].isin(months_a)]
                                                    ["equilibrium_gap_pct"].max())}
            if sp_prev is not None:
                row["price_gbm_delta"] = comp.loc[m, f"gbm_delta_{g}GW"].mean()
                row["spread_gbm_delta"] = sp_prev[a]
            rows.append(row)
    res = pd.DataFrame(rows)
    res["price_change_pct"] = 100 * (res["price_lp"] / res["price_E"] - 1)
    res["spread_change_pct"] = 100 * (res["spread_lp"] / res["spread_E"] - 1)
    res["revenue_vs_price_taker_pct"] = 100 * (res["revenue_equilibrium"] / res["revenue_price_taker"] - 1)
    ref = training_reference(proc, start)
    cov = coverage(to_hours(to_quarter_hours(raw, gas, co2, pumping), REAL_VARIABLES), ref)
    res = res.merge(cov[["all_in_range_excl_ccgt_pct"]].reset_index(), on="year", how="left")
    res.to_csv(out / "annual_summary.csv", index=False, float_format="%.2f")
    cov.to_csv(out / "coverage.csv", float_format="%.1f")

    yearly_figure(res, gws, out / "lp_spread_revenue.png")
    profile_figure(hourly, gws, [a for a in PROFILE_YEARS if a in set(year)] or sorted(set(year))[:1],
                   comp is not None, out / "lp_profile.png")
    note = ["Derived from the confidential ENGIE base-case forecast: internal use only.",
            f"Fixed inputs not in the forecast: gas {gas:.1f} €/MWh, CO2 {co2:.1f} €/t, "
            f"pumping {pumping:.0f} MW.",
            "Constant installed power per scenario. Price response learned from OMIE curves "
            "Oct 2025-Nov 2026.",
            "revenue_price_taker = a battery that does not move prices; revenue_equilibrium = prices react."]
    wb = Workbook()
    for name, df in (("Summary", res), ("Coverage", cov.reset_index())):
        ws = wb.active if name == "Summary" else wb.create_sheet(name)
        ws.title = name
        ws.sheet_view.showGridLines = False
        ws["A1"], ws["A1"].font = f"ENGIE forecast with BESS in equilibrium: {name}", F_TITLE
        for i, txt in enumerate(note):
            ws.cell(row=2 + i, column=1, value=txt).font = F_NOTE
        excel_table(ws, 3 + len(note), df, {c: "0.0" for c in df.columns if df[c].dtype.kind == "f"})
    wb.save(out / "lp_forecast.xlsx")

    pd.set_option("display.width", 220)
    print("\nMonthly equilibrium gap (%): median / max per GW")
    print(diag.groupby("gw")["equilibrium_gap_pct"].agg(["median", "max"]).round(1).to_string())
    g = max(gws)
    cols = ["year", "price_E", "price_lp", "spread_E", "spread_lp", "spread_change_pct",
            "revenue_price_taker", "revenue_equilibrium", "cycles_per_day", "equilibrium_gap_pct_max",
            "all_in_range_excl_ccgt_pct"]
    print(f"\n{g} GW:")
    print(res[res["gw"] == g][cols].round(1).to_string(index=False))
    print(f"\nSaved to {out.relative_to(ROOT)}/ (ignored by git)")


def yearly_figure(res: pd.DataFrame, gws: list[int], out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4))
    g0 = res[res["gw"] == gws[0]].set_index("year")
    ax = axes[0]
    ax.plot(g0.index, g0["spread_E"], color=INK, linewidth=2.4, label="ENGIE forecast (no extra BESS)")
    for g in gws:
        s = res[res["gw"] == g].set_index("year")
        ax.plot(s.index, s["spread_lp"], color=BLUES.get(g, "#4b8fdd"), marker="o", markersize=4,
                linewidth=1.8, label=f"LP + price response, {g} GW")
    if "spread_gbm_delta" in res:
        s = res[res["gw"] == max(gws)].set_index("year")
        ax.plot(s.index, s["spread_gbm_delta"], color=ORANGE, linestyle="--", linewidth=1.6,
                label=f"Previous emulator (gbm Δ), {max(gws)} GW")
    ax.set_title("Mean daily 2 h spread (€/MWh)", loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=8)
    style(ax)
    ax = axes[1]
    ax.plot(g0.index, g0["revenue_price_taker"], color=INK, linewidth=2.4,
            label="Price taker (prices do not react)")
    for g in gws:
        s = res[res["gw"] == g].set_index("year")
        ax.plot(s.index, s["revenue_equilibrium"], color=BLUES.get(g, "#4b8fdd"), marker="o", markersize=4,
                linewidth=1.8, label=f"Equilibrium, {g} GW")
    ax.set_title("Revenue per MW of battery (€/MW/day)", loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=8)
    style(ax)
    for a in axes:
        a.set_xlabel("Year", fontsize=9, color=INK_2)
    fig.suptitle("ENGIE base-case forecast with BESS in price equilibrium", x=0.01, ha="left", fontsize=12,
                 color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def profile_figure(hourly: pd.DataFrame, gws: list[int], years: list[int], with_previous: bool,
                   out: Path) -> None:
    g = max(gws)
    hour = hourly["timestamp_utc"].dt.tz_convert(TZ)
    fig, axes = plt.subplots(1, len(years), figsize=(5.6 * len(years), 4.4), sharey=True, squeeze=False)
    previous = None
    if with_previous:
        path = ROOT / "data" / "processed" / "forecast_adjusted" / "forecast_adjusted.parquet"
        previous = pd.read_parquet(path)
        previous = hourly[["timestamp_utc"]].merge(previous, on="timestamp_utc", how="left")
    for ax, a in zip(axes[0], years, strict=True):
        m = (hour.dt.year == a).to_numpy()
        def by_hour(x, m=m):
            return x[m].groupby(hour[m].dt.hour).mean()

        ax.plot(range(24), by_hour(hourly["p_engie"]), color=INK, linewidth=2.4, label="ENGIE forecast")
        ax.plot(range(24), by_hour(hourly[f"lp_{g}GW"]), color=BLUES.get(g, "#1f5fae"), linewidth=2,
                label=f"LP + price response, {g} GW")
        if previous is not None and f"gbm_delta_{g}GW" in previous:
            ax.plot(range(24), by_hour(previous[f"gbm_delta_{g}GW"]), color=ORANGE, linestyle="--",
                    linewidth=1.6, label=f"Previous emulator (gbm Δ), {g} GW")
        ax.set_title(str(a), loc="left", fontsize=11, color=INK)
        ax.set_xticks(range(0, 24, 3))
        ax.set_xlabel("Hour of day (local time)", fontsize=9, color=INK_2)
        style(ax)
    axes[0][0].set_ylabel("Mean day-ahead price (€/MWh)", fontsize=9, color=INK_2)
    axes[0][0].legend(frameon=False, fontsize=8)
    fig.suptitle(f"Mean price by hour with {g} GW of BESS", x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
