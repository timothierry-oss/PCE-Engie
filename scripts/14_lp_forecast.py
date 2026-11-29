"""Reference chain ("route B"): battery LP in equilibrium with the price response, on ENGIE's forecast.

    uv run python scripts/14_lp_forecast.py                               # base case, 2 h, constant GW grid
    uv run python scripts/14_lp_forecast.py --scenario illustrative_test  # a trajectory of config forecast
    uv run python scripts/14_lp_forecast.py --duration 4                  # 4 h batteries, separate outputs
    uv run python scripts/14_lp_forecast.py --case base_case --years 2027 2028   # quick test
    uv run python scripts/14_lp_forecast.py --damping 0.5 --gw 5 10 17    # sensitivity (response.damping)
    uv run python scripts/14_lp_forecast.py --gw 5 10 17 \
        --response 20251001_20261112_train20251001_20260430                # response learned on a sub-period
    uv run python scripts/14_lp_forecast.py --horizon day                 # one LP per day (day-ahead view)
    uv run python scripts/14_lp_forecast.py --embedded-storage estimated  # B(t) GW already in the forecast
    uv run python scripts/14_lp_forecast.py --years 2027 2030 --step-gw 0.125   # precision check (phase 5.2)

Combines the two pieces of scripts/13_price_response.py: the LP (energy, power and cycles respected by
construction) decides the fleet's schedule and the price response, learned from OMIE's curves, says how much
the price moves with that schedule. One equilibrium LP per month and per fleet
(pce68.dispatch.equilibrium.monthly_equilibrium), with ENGIE's hourly forecast as the price without
batteries p0. Column mapping and assumptions: header of pce68.model.forecast; scenarios: pce68.scenarios.

Scenarios (--scenario): "grid" = one fleet per constant power of config forecast.gw; otherwise the name of a
trajectory of config forecast.trajectories (GW installed changing month by month).

Battery duration (--duration, default config battery.duration_hours): the price response does not depend on
it (learned from shifts of d MW), but its end-to-end validation (script 13) used the duration stored in the
response model; the outputs say so when they differ.

Damping (--damping alpha, see config response.damping and pce68.model.response.damped): the response is
multiplied by alpha, a SENSITIVITY to the existing flexibility the curves keep fixed. --gw restricts the
constant grid (e.g. to keep the sensitivity runs short); both add a suffix to the variant name.

Learning period (--response, phase 3.3): another price response of script 13 (--train), e.g. learned on one
season only. The fixed inputs (gas, CO2, pumping) are then the medians of that period, the response's domain.
Adds _train<period> to the variant name. Default: config forecast.response_model (whole period).

Foresight horizon (--horizon, phase 3.4): "month" (default) = one LP per month, energy can move between days
with perfect foresight of the month; "day" = one LP per day, starting and ending at the boundary charge, as a
day-ahead bidder who only knows tomorrow's prices. Adds _daily to the variant name.

Batteries already in the forecast (--embedded-storage, phase 5.1, config forecast.embedded_storage): "none"
(default) = 0 GW; "estimated" = B(t) implied by the forecast's own balance
(pce68.model.forecast.implied_storage, an UPPER BOUND, written to
data/processed/controles/implied_storage.csv); "manual" = values given by ENGIE. A fleet of X GW is then X GW
installed IN TOTAL: only X - B(t) GW are added to the forecast, and the years where X <= B(t) are marked
already_in_forecast and not computed (revenue, price and spread left empty). Revenue per MW = revenue of the
ADDED fleet per added MW. Adds _b-<mode> to the variant name. LIMIT: the price response was learned on a
market almost without batteries; on a forecast that already holds storage it probably overstates the effect of
each GW added.

Other options: --years (a subset of the years, adds _y<years> to the variant name so that a quick test never
overwrites a full run), --step-gw (width of the LP power tranches instead of config forecast.step_gw, adds
_step<width>; used for the precision check of phase 5.2) and --out (output folder, used by
scripts/run_uncertainty.py; the variant name is then the folder name).

CONFIDENTIAL ENGIE DATA: everything goes to
data/processed/forecast_lp/<case>_<duration>h_<scenario>[_a<alpha>][_gw<list>][_train<period>][_daily]/
(ignored by git), never to
reports/. Outputs (texts in English):

    forecast_lp.parquet      per hour: p_engie and, per fleet, price with batteries, net power, installed MW
    annual_summary.csv       per year and fleet: GW installed in total, already in the forecast and added,
                             status, price, spread, price-taker and equilibrium revenue (€/MW/day and
                             k€/MW/year), cycles, equilibrium gap; previous emulator (gbm_delta, script 12)
                             when available
    monthly_diagnostics.csv  installed MW, revenue and equilibrium gap (% and €/MW/day) of each monthly LP
    monthly_summary.csv      per month and fleet: prices, spreads, revenue per MW vs price taker
    seasonal_summary.csv     the same per year and meteorological season (DJF = Jan, Feb, Dec of the year)
    lp_seasons.png           revenue per MW relative to the price taker, by season (mean over the years)
    coverage.csv             % of hours outside the training domain, per year
    lp_forecast.xlsx         summary, diagnostics and coverage
    lp_spread_revenue.png    spread and revenue per year
    lp_profile.png           mean price by hour of the day in two years
"""

from __future__ import annotations

import argparse
import os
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
from pce68.dispatch.equilibrium import HORIZONS, monthly_equilibrium
from pce68.excel import F_NOTE, F_TITLE
from pce68.excel import table as excel_table
from pce68.features.metrics import daily_spread, fleet_metrics_by, season
from pce68.model.forecast import (
    EMBEDDED_MODES,
    IMPLIED_STORAGE_NOTE,
    REAL_VARIABLES,
    TZ,
    coverage,
    embedded_storage_gw,
    fixed_assumptions,
    implied_storage,
    read_forecast,
    select_case,
    to_hourly,
    to_hours,
    to_quarter_hours,
    training_reference,
)
from pce68.model.impact import variables
from pce68.model.response import damped
from pce68.scenarios import added_by_month, constant_by_month, trajectory_by_month, yearly_by_month
from pce68.units import eur_mw_day_to_keur_mw_year, gw_label

ROOT = Path(__file__).resolve().parents[1]
INK, INK_2, GREY = "#0b0b0b", "#52514e", "#898781"
# sequential blue ramp (light -> dark) to order the powers
RAMP = ["#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95",
        "#104281", "#0d366b"]
ORANGE = "#eb6834"
PROFILE_YEARS = (2028, 2035)
PROGRESS_EVERY_MONTHS = 12
GRID = "grid"
COMPUTED, ALREADY, PARTLY = "computed", "already_in_forecast", "partly_in_forecast"


def style(ax) -> None:
    ax.grid(axis="y", color="#e6e5e0", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GREY)
    ax.tick_params(colors=INK_2, labelsize=9)


def colours(n: int) -> list[str]:
    """n colours of the blue ramp, light -> dark, evenly spread."""
    if n == 1:
        return [RAMP[-3]]
    return [RAMP[i] for i in np.linspace(0, len(RAMP) - 1, n).round().astype(int)]


def yearly_spread(ts: pd.Series, price, hours: float) -> pd.Series:
    """Mean daily spread of each local year (hourly prices)."""
    d = daily_spread(pd.DataFrame({"timestamp_utc": ts, "price_es": np.asarray(price),
                                   "resolution_min": 60}), hours)
    return d.groupby(pd.to_datetime(d["local_day"]).dt.year)[d.columns[1]].mean()


def fleets_for(scenario: str, fc: dict, months: list[str], max_gw: float,
               gw_list: list[float] | None = None) -> tuple[dict, bool]:
    """{fleet name: installed MW per month} and whether the scenario is illustrative."""
    if scenario == GRID:
        gws = gw_list or fc["gw"]
        return {gw_label(g): constant_by_month(g, months, max_gw) * 1000 for g in gws}, False
    trajectories = fc.get("trajectories") or {}
    if scenario not in trajectories:
        raise SystemExit(f"unknown scenario {scenario!r}: use '{GRID}' or one of {sorted(trajectories)}")
    tr = trajectories[scenario]
    try:
        gw = trajectory_by_month(tr["gw"], months, max_gw)
    except ValueError as e:
        raise SystemExit(f"trajectory {scenario!r}: {e}. Fill it in config forecast.trajectories "
                         "(values marked A FOURNIR).") from e
    return {scenario: gw * 1000}, bool(tr.get("illustrative"))


def price_column(name: str, scenario: str) -> str:
    return f"lp_{name}GW" if scenario == GRID else f"lp_{name}"


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    fc, sim = cfg["forecast"], cfg["simulation_lp"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", help="forecast case of config forecast.cases (default: the first one)")
    ap.add_argument("--scenario", default=GRID, help=f"'{GRID}' (constant GW of forecast.gw) or a trajectory")
    ap.add_argument("--duration", type=float, default=float(cfg["battery"]["duration_hours"]),
                    help="battery duration in hours (default: config battery.duration_hours)")
    ap.add_argument("--years", type=int, nargs="+", help="only these years (default: all)")
    ap.add_argument("--damping", type=float, default=1.0,
                    help="price response x alpha in [0, 1] (sensitivity, config response.damping)")
    ap.add_argument("--gw", type=float, nargs="+", help="constant powers instead of config forecast.gw")
    ap.add_argument("--response", help="suffix of data/processed/price_response_<suffix>.joblib (script 13 "
                                       "--train; default: config forecast.response_model)")
    ap.add_argument("--horizon", choices=HORIZONS, default="month",
                    help="LP horizon: 'month' (default, perfect foresight of the month) or 'day'")
    storage_cfg = fc["embedded_storage"]
    ap.add_argument("--embedded-storage", choices=EMBEDDED_MODES, default=storage_cfg["mode"],
                    help="GW of batteries already in the forecast, B(t) (config forecast.embedded_storage)")
    ap.add_argument("--step-gw", type=float, help="width of the LP power tranches (default: config "
                                                  "forecast.step_gw)")
    ap.add_argument("--out", help="output folder (default: <lp_output>/<variant name>)")
    args = ap.parse_args()
    case = select_case(fc, args.case)
    bat = Battery(**{**cfg["battery"], "duration_hours": args.duration})
    proc = ROOT / cfg["data"]["processed_dir"]
    step_gw = float(args.step_gw if args.step_gw is not None else fc["step_gw"])
    step_mw = step_gw * 1000

    other_response = args.response is not None and args.response != fc["response_model"]
    package = joblib.load(proc / f"price_response_{args.response or fc['response_model']}.joblib")
    resp, fundamentals = package["response"], package["fundamentals"]
    max_gw = float(np.max(np.abs(package["levels_mw"]))) / 1000
    validated_h = package.get("validation_duration_h")
    if other_response:  # medians of the period the response was learned on
        start, end = (pd.Timestamp(package[k], tz="UTC") for k in ("train_start", "train_end"))
    else:  # reference: unchanged since the validation of 26/11/2026
        start, end = pd.Timestamp(fc["response_model"][:8], tz="UTC"), None
    first, last = ((package["train_start"], package["train_end"]) if "train_start" in package
                   else package["period"].split("_"))
    learned = f"{pd.Timestamp(first):%b %Y}-{pd.Timestamp(last):%b %Y}"
    gas, co2, pumping = fixed_assumptions(proc, start, fc["assumptions"], end)

    variant = f"{case['name']}_{args.duration:g}h_{args.scenario}"
    if args.damping != 1:
        variant += f"_a{args.damping:g}"
    if args.gw:
        variant += "_gw" + "-".join(gw_label(g) for g in args.gw)
    if other_response:
        variant += f"_train{start:%Y%m%d}_{end:%Y%m%d}"
    if args.horizon == "day":
        variant += "_daily"
    if args.embedded_storage != "none":
        variant += f"_b-{args.embedded_storage}"
    if step_gw != float(fc["step_gw"]):
        variant += f"_step{step_gw:g}"
    if args.years:
        variant += "_y" + "-".join(str(y) for y in sorted(args.years))
    out = ROOT / fc["lp_output"] / variant
    if args.out:
        out = Path(args.out) if Path(args.out).is_absolute() else ROOT / args.out
        variant = out.name
    print(f"Variant {variant}. Fixed assumptions: gas {gas:.1f} €/MWh, CO2 {co2:.1f} €/t, "
          f"pumping consumption {pumping:.0f} MW")

    raw, warnings = read_forecast(ROOT / case["file"])
    for w in warnings:
        print("  repaired value:", w)
    evening = tuple(storage_cfg["evening_hours"])
    try:  # on the whole forecast: one value per year, a subset of years does not change it
        embedded = embedded_storage_gw(args.embedded_storage, raw, args.duration, storage_cfg.get("manual"),
                                       evening)
    except ValueError as e:
        raise SystemExit(str(e)) from e
    if args.embedded_storage == "estimated":
        durations = sorted({*map(float, storage_cfg["durations_h"]), args.duration})
        path = ROOT / storage_cfg["output"]
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp")  # atomic: variants may run in parallel
        implied_storage(raw, durations, evening).to_csv(tmp, index=False, float_format="%.3f")
        os.replace(tmp, path)
        print(f"Implied storage per year written to {path.relative_to(ROOT)} ({IMPLIED_STORAGE_NOTE})")
    if args.years:
        raw = raw[raw["FechaLocal"].dt.year.isin(args.years)].reset_index(drop=True)
    z = variables(to_hourly(raw, gas, co2, pumping).rename(columns={"p_engie": "p0"}), fundamentals)
    missing = set(package["columns"]) - set(z.columns)
    if missing:
        raise SystemExit(f"variables missing for the response: {sorted(missing)}")
    local = z["timestamp_utc"].dt.tz_convert(TZ)
    month, day = local.dt.strftime("%Y-%m").to_numpy(), local.dt.date.to_numpy()
    months = list(pd.unique(month))
    totals, illustrative = fleets_for(args.scenario, fc, months, max_gw, args.gw)
    embedded_mw = yearly_by_month(embedded, months) * 1000
    fleets, already = {}, {}  # MW ADDED to the forecast per month, and the months already in the forecast
    for name, total_mw in totals.items():
        added_gw, already[name] = added_by_month(total_mw / 1000, embedded_mw / 1000)
        fleets[name] = added_gw * 1000
    out.mkdir(parents=True, exist_ok=True)  # only once the scenario is valid
    if illustrative:
        print("WARNING: ILLUSTRATIVE scenario, made-up values to test the code. Never quote its results.")
    print(f"Forecast: {len(z):,} hours, {len(months)} months, fleets {list(fleets)}, "
          f"tranches of {step_mw:.0f} MW", flush=True)
    if args.embedded_storage != "none":
        print(f"Batteries already in the forecast ({args.embedded_storage}), GW per year: "
              + ", ".join(f"{y}: {v:.2f}" for y, v in embedded.items() if y in set(local.dt.year)))
        for name, a in already.items():
            if a.any():
                print(f"  fleet {name}: {int(a.sum())} of {len(a)} months already in the forecast "
                      "(not computed)")

    t0 = time.perf_counter()

    def progress(k, n):
        if k % PROGRESS_EVERY_MONTHS == 0 or k == n:
            print(f"  {k}/{n} months, {time.perf_counter() - t0:.0f} s", flush=True)

    p0, h = z["p0"].to_numpy(float), np.ones(len(z))
    results, pt, diag = monthly_equilibrium(
        p0, h, month, day, lambda idx: damped(resp.evaluator(z.iloc[idx]), args.damping), fleets, step_mw,
        bat,
        float(sim["boundary_charge"]), float(sim["penalty_eur_mwh"]), progress, horizon=args.horizon)

    hourly = pd.DataFrame({"timestamp_utc": z["timestamp_utc"], "p_engie": p0})
    month_index = pd.Series(range(len(months)), index=months)[month].to_numpy()
    for name, (d, price) in results.items():
        hourly[price_column(name, args.scenario)] = price
        hourly[f"net_charge_mw_{name}"] = d
        hourly[f"installed_mw_{name}"] = fleets[name][month_index]  # MW added to the forecast
        if args.embedded_storage != "none":
            hourly[f"installed_total_mw_{name}"] = totals[name][month_index]
    hourly.to_parquet(out / "forecast_lp.parquet", index=False)
    diag = with_totals(diag, months, totals, embedded_mw, already)
    diag.to_csv(out / "monthly_diagnostics.csv", index=False, float_format="%.3f")

    # previous emulator (script 12, same case), for the constant powers it has
    previous = ROOT / fc["output"] / case["name"] / "forecast_adjusted.parquet"
    comp = (hourly[["timestamp_utc"]].merge(pd.read_parquet(previous), on="timestamp_utc", how="left")
            if previous.exists() and args.scenario == GRID else None)

    res = annual_summary(results, fleets, diag, hourly, pt, p0, local, day, comp, bat)
    ref = training_reference(proc, start)
    cov = coverage(to_hours(to_quarter_hours(raw, gas, co2, pumping), REAL_VARIABLES), ref)
    res = res.merge(cov[["all_in_range_excl_ccgt_pct"]].reset_index(), on="year", how="left")
    res.insert(0, "variant", variant)
    res.to_csv(out / "annual_summary.csv", index=False, float_format="%.3f")
    cov.to_csv(out / "coverage.csv", float_format="%.1f")

    monthly, seasonal = period_summaries(hourly, results, fleets, pt, p0, local, month_index, bat)
    monthly.insert(0, "variant", variant)
    seasonal.insert(0, "variant", variant)
    monthly.to_csv(out / "monthly_summary.csv", index=False, float_format="%.3f")
    seasonal.to_csv(out / "seasonal_summary.csv", index=False, float_format="%.3f")

    note = notes(fc, case, args, bat, validated_h, illustrative, gas, co2, pumping, step_mw, learned,
                 other_response)
    title = f"ENGIE forecast ({case['name']}) with BESS in price equilibrium, {args.duration:g} h"
    if args.embedded_storage != "none":
        title += f", B(t) {args.embedded_storage} already in the forecast"
    if illustrative:
        title = "ILLUSTRATIVE, NOT A SCENARIO. " + title
    if args.damping != 1:
        title += f", SENSITIVITY response x {args.damping:g}"
    if other_response:
        title += f", SENSITIVITY response learned {learned}"
    yearly_figure(res, list(fleets), args.scenario, title, out / "lp_spread_revenue.png")
    years = [a for a in PROFILE_YEARS if a in set(local.dt.year)] or sorted(set(local.dt.year))[:1]
    profile_figure(hourly, list(results)[-1], args.scenario, years, comp, title, out / "lp_profile.png")
    seasons_figure(seasonal, list(fleets), args.scenario, title, out / "lp_seasons.png")
    wb = Workbook()
    sheets = (("Summary", res), ("Seasons", seasonal), ("Monthly", monthly), ("Monthly diagnostics", diag),
              ("Coverage", cov.reset_index()))
    for name, df in sheets:
        ws = wb.active if name == "Summary" else wb.create_sheet(name)
        ws.title = name
        ws.sheet_view.showGridLines = False
        ws["A1"], ws["A1"].font = f"{title}: {name}", F_TITLE
        for i, txt in enumerate(note):
            ws.cell(row=2 + i, column=1, value=txt).font = F_NOTE
        excel_table(ws, 3 + len(note), df, {c: "0.0" for c in df.columns if df[c].dtype.kind == "f"})
    wb.save(out / "lp_forecast.xlsx")

    pd.set_option("display.width", 220)
    print("\nMonthly equilibrium gap: median / max (%) and mean (€/MW/day), per fleet")
    gaps = diag.groupby("fleet", sort=False).agg(gap_pct_median=("gap_pct", "median"),
                                                 gap_pct_max=("gap_pct", "max"),
                                                 gap_eur_mw_day=("gap_eur_mw_day", "mean"))
    print(gaps.round(2).to_string())
    last = list(fleets)[-1]
    cols = ["year", "installed_gw_total", "added_gw", "status", "price_E", "spread_E", "spread_lp",
            "revenue_price_taker_eur_mw_day", "revenue_equilibrium_eur_mw_day",
            "revenue_equilibrium_keur_mw_year", "cycles_per_day", "equilibrium_gap_eur_mw_day",
            "all_in_range_excl_ccgt_pct"]
    print(f"\n{last}:")
    print(res[res["fleet"] == last][cols].round(1).to_string(index=False))
    shown = out.relative_to(ROOT) if out.is_relative_to(ROOT) else out
    print(f"\nSaved to {shown}/ (ignored by git)")


def with_totals(diag: pd.DataFrame, months: list[str], totals: dict, embedded_mw: np.ndarray,
                already: dict) -> pd.DataFrame:
    """Adds to the monthly diagnostics the MW installed in total and already in the forecast, and the status.

    `installed_mw` stays the MW ADDED to the forecast (the fleet the LP plans). Months already in the forecast
    (total <= embedded) are not computed: their gap is left empty.
    """
    k = pd.Series(range(len(months)), index=months)[diag["month"]].to_numpy()
    fleet = diag["fleet"].to_numpy()
    total = np.array([totals[f][i] for f, i in zip(fleet, k, strict=True)])
    done = np.array([already[f][i] for f, i in zip(fleet, k, strict=True)], bool)
    out = diag.copy()
    out.insert(out.columns.get_loc("installed_mw") + 1, "total_mw", total)
    out.insert(out.columns.get_loc("total_mw") + 1, "embedded_mw", embedded_mw[k])
    out.insert(out.columns.get_loc("embedded_mw") + 1, "status", np.where(done, ALREADY, COMPUTED))
    out.loc[done, ["gap_pct", "gap_eur_mw_day"]] = np.nan
    return out


def annual_summary(results, fleets, diag, hourly, pt, p0, local, day, comp, bat) -> pd.DataFrame:
    """One row per (fleet, year). Revenues per MW ADDED: fleet revenue / sum of added MW x days.

    installed_gw_total = GW installed in total (the scenario), embedded_gw = already in the forecast,
    added_gw = simulated; status: computed, already_in_forecast (nothing simulated: price, spread and revenue
    left empty) or partly_in_forecast (some months only).
    """
    year = local.dt.year.to_numpy()
    month = local.dt.strftime("%Y-%m").to_numpy()
    sp0 = yearly_spread(hourly["timestamp_utc"], p0, bat.duration_hours)
    diag = diag.assign(year=diag["month"].str[:4].astype(int),
                       days=diag["month"].map(pd.Series(day).groupby(month).nunique()))
    rows = []
    for name, (d, price) in results.items():
        sp = yearly_spread(hourly["timestamp_utc"], price, bat.duration_hours)
        col_prev = f"gbm_delta_{name}GW"
        sp_prev = (yearly_spread(hourly["timestamp_utc"], comp[col_prev], bat.duration_hours)
                   if comp is not None and col_prev in comp else None)
        dg = diag[diag["fleet"] == name]
        for a in sorted(set(year)):
            m = year == a
            ndays = len(set(day[m]))
            g = dg[dg["year"] == a]
            mw_days = float((g["installed_mw"] * g["days"]).sum())
            ok = mw_days > 0
            revenue = float(-(d[m] * price[m]).sum())
            gap = float((g["gap_eur_mw_day"].fillna(0) * g["installed_mw"] * g["days"]).sum())
            discharged = float(np.clip(-d[m], 0, None).sum())
            n_already = int((g["status"] == ALREADY).sum())
            status = ALREADY if n_already == len(g) else PARTLY if n_already else COMPUTED
            row = {"year": a, "fleet": name,
                   "installed_gw_total": float((g["total_mw"] * g["days"]).sum()) / ndays / 1000,
                   "embedded_gw": float((g["embedded_mw"] * g["days"]).sum()) / ndays / 1000,
                   "added_gw": mw_days / ndays / 1000, "status": status,
                   "price_E": p0[m].mean(), "price_lp": price[m].mean() if ok else np.nan,
                   "spread_E": sp0[a], "spread_lp": sp[a] if ok else np.nan,
                   "revenue_price_taker_eur_mw_day": float(-(pt[m] * p0[m]).sum()) / ndays,
                   "revenue_equilibrium_eur_mw_day": revenue / mw_days if ok else np.nan,
                   "cycles_per_day": discharged / (mw_days * bat.duration_hours) if ok else np.nan,
                   "equilibrium_gap_pct_max": float(g["gap_pct"].max()) if ok else np.nan,
                   "equilibrium_gap_eur_mw_day": gap / mw_days if ok else np.nan}
            if sp_prev is not None:
                row["price_gbm_delta"] = comp.loc[m, col_prev].mean()
                row["spread_gbm_delta"] = sp_prev[a]
            rows.append(row)
    res = pd.DataFrame(rows)
    for c in ("revenue_price_taker", "revenue_equilibrium", "equilibrium_gap"):
        res[f"{c}_keur_mw_year"] = eur_mw_day_to_keur_mw_year(res[f"{c}_eur_mw_day"])
    res["price_change_pct"] = 100 * (res["price_lp"] / res["price_E"] - 1)
    res["spread_change_pct"] = 100 * (res["spread_lp"] / res["spread_E"] - 1)
    res["revenue_vs_price_taker_pct"] = 100 * (res["revenue_equilibrium_eur_mw_day"]
                                               / res["revenue_price_taker_eur_mw_day"] - 1)
    return res


def period_summaries(hourly, results, fleets, pt, p0, local, month_index,
                     bat) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per month and per (year, season): prices, spreads, revenue per MW and vs the price taker."""
    base = pd.DataFrame({"timestamp_utc": hourly["timestamp_utc"], "resolution_min": 60, "base_price": p0,
                         "month": local.dt.strftime("%Y-%m").to_numpy(), "year": local.dt.year.to_numpy(),
                         "season": season(local.dt.month)})
    taker = base.assign(fleet_price=p0, fleet_mw=pt, installed_mw=1.0)
    out = {}
    for key in (["month"], ["year", "season"]):
        pt_rev = fleet_metrics_by(taker, key, bat.duration_hours).set_index(key)["revenue_eur_mw_day"]
        parts = []
        for name, (d, price) in results.items():
            df = base.assign(fleet_price=price, fleet_mw=d, installed_mw=fleets[name][month_index])
            r = fleet_metrics_by(df, key, bat.duration_hours)
            r.insert(0, "fleet", name)
            r["price_taker_eur_mw_day"] = pt_rev.reindex(pd.MultiIndex.from_frame(r[key]) if len(key) > 1
                                                         else r[key[0]]).to_numpy()
            parts.append(r)
        r = pd.concat(parts, ignore_index=True)
        r["revenue_keur_mw_year"] = eur_mw_day_to_keur_mw_year(r["revenue_eur_mw_day"])
        r["revenue_vs_price_taker_pct"] = 100 * (r["revenue_eur_mw_day"] / r["price_taker_eur_mw_day"] - 1)
        out[key[-1]] = r
    return out["month"], out["season"]


def seasons_figure(seasonal: pd.DataFrame, fleets: list[str], scenario: str, title: str, out: Path) -> None:
    """Revenue per MW relative to the price taker, by season, mean over the years."""
    order = ["DJF", "MAM", "JJA", "SON"]
    m = seasonal.groupby(["fleet", "season"])["revenue_vs_price_taker_pct"].mean().unstack("season")[order]
    fig, ax = plt.subplots(figsize=(10, 4.4))
    width = 0.8 / len(fleets)
    for i, (f, c) in enumerate(zip(fleets, colours(len(fleets)), strict=True)):
        ax.bar(np.arange(4) + (i - (len(fleets) - 1) / 2) * width, m.loc[f], width=width, color=c,
               label=f"{f}{' GW' if scenario == GRID else ''}")
    ax.set_xticks(range(4), ["Winter (DJF)", "Spring (MAM)", "Summer (JJA)", "Autumn (SON)"])
    ax.axhline(0, color=GREY, linewidth=1)
    ax.set_ylabel("Revenue per MW vs price taker (%)", fontsize=9, color=INK_2)
    ax.legend(frameon=False, fontsize=7, loc="upper left", bbox_to_anchor=(1.01, 1))  # outside the bars
    style(ax)
    fig.suptitle(title + ": revenue loss by season (mean over the years)", x=0.01, ha="left", fontsize=10,
                 color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def notes(fc, case, args, bat, validated_h, illustrative, gas, co2, pumping, step_mw, learned: str,
          other_response: bool) -> list[str]:
    """Lines written at the top of every sheet: what the numbers assume."""
    baseline = fc["baseline_assumption"] if args.embedded_storage == "none" else (
        f"Batteries already in the forecast B(t): mode '{args.embedded_storage}'"
        + (" (implied by the forecast's own hourly balance, deficit / battery duration). "
           + IMPLIED_STORAGE_NOTE if args.embedded_storage == "estimated" else " (values given in config). ")
        + " A fleet of X GW = X GW installed in total; only X - B(t) is added, years with X <= B(t) are "
          "already_in_forecast and not computed. Revenue per MW = revenue per MW added. LIMIT: the price "
          "response was learned on a market almost without batteries and probably overstates the effect of "
          "each GW added to a forecast that already holds storage.")
    note = ["Derived from the confidential ENGIE forecast: internal use only.",
            f"Forecast case: {case['name']} ({case['file']}). {baseline}",
            f"Fixed inputs not in the forecast: gas {gas:.1f} €/MWh, CO2 {co2:.1f} €/t, "
            f"pumping {pumping:.0f} MW. Changing gas here would not change the forecast price, which carries "
            "ENGIE's own gas assumption.",
            f"Battery: {bat.duration_hours:g} h, round-trip efficiency {bat.round_trip_efficiency:g}, "
            f"{bat.max_cycles_per_year} cycles/year; LP tranches of {step_mw:.0f} MW; "
            + ("perfect foresight within each month." if args.horizon == "month" else
             "one LP per DAY: only the next day's prices are known; each day starts and ends at the "
             "boundary charge (config simulation_lp.boundary_charge)."),
            f"Price response learned from OMIE curves {learned}; outside that domain it is "
            "extrapolated (see Coverage).",
            "revenue_price_taker = a battery that does not move prices; revenue_equilibrium = prices react.",
            "equilibrium_gap = what a MW could still gain by changing its plan (a check of the solution)."]
    if validated_h is not None and float(validated_h) != bat.duration_hours:
        note.append(f"The price response does not depend on the duration, but its end-to-end validation "
                    f"(script 13) used {float(validated_h):g} h fleets, not {bat.duration_hours:g} h.")
    if args.damping != 1:
        note.append(f"SENSITIVITY: price response multiplied by {args.damping:g} (existing flexibility that "
                    "would react to the batteries; not an estimate).")
    if other_response:
        note.append(f"SENSITIVITY to the learning period: response learned on {learned} only "
                    "(script 13 --train); fixed inputs = medians of that period.")
    if args.scenario == GRID:
        note.append("Constant installed power per fleet (GW in Spain, in total).")
    else:
        note.append(f"Trajectory '{args.scenario}': GW installed on 31/12 of each year, "
                    "interpolated monthly.")
    if illustrative:
        note.append("ILLUSTRATIVE TRAJECTORY: made-up values to test the code. NOT A SCENARIO: do not quote.")
    return note


def yearly_figure(res: pd.DataFrame, fleets: list[str], scenario: str, title: str, out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.6))
    base = res[res["fleet"] == fleets[0]].set_index("year")
    cols = colours(len(fleets))
    unit = " GW" if scenario == GRID else ""
    ax = axes[0]
    ax.plot(base.index, base["spread_E"], color=INK, linewidth=2.4, label="ENGIE forecast (no extra BESS)")
    for f, c in zip(fleets, cols, strict=True):
        s = res[res["fleet"] == f].set_index("year")
        ax.plot(s.index, s["spread_lp"], color=c, marker="o", markersize=3, linewidth=1.6, label=f"{f}{unit}")
    if "spread_gbm_delta" in res:
        s = res[res["fleet"] == fleets[-1]].set_index("year")
        ax.plot(s.index, s["spread_gbm_delta"], color=ORANGE, linestyle="--", linewidth=1.6,
                label=f"Previous emulator (gbm Δ), {fleets[-1]} GW")
    ax.set_title("Mean daily spread over the battery duration (€/MWh)", loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=7, ncol=2)
    style(ax)
    ax = axes[1]
    ax.plot(base.index, base["revenue_price_taker_keur_mw_year"], color=INK, linewidth=2.4,
            label="Price taker (prices do not react)")
    for f, c in zip(fleets, cols, strict=True):
        s = res[res["fleet"] == f].set_index("year")
        ax.plot(s.index, s["revenue_equilibrium_keur_mw_year"], color=c, marker="o", markersize=3,
                linewidth=1.6, label=f"{f}{unit}")
    ax.set_title("Revenue per MW of battery (k€/MW/year)", loc="left", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=7, ncol=2)
    style(ax)
    for a in axes:
        a.set_xlabel("Year", fontsize=9, color=INK_2)
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


def profile_figure(hourly: pd.DataFrame, name: str, scenario: str, years: list[int], comp, title: str,
                   out: Path) -> None:
    hour = hourly["timestamp_utc"].dt.tz_convert(TZ)
    fig, axes = plt.subplots(1, len(years), figsize=(5.6 * len(years), 4.4), sharey=True, squeeze=False)
    for ax, a in zip(axes[0], years, strict=True):
        m = (hour.dt.year == a).to_numpy()

        def by_hour(x, m=m):
            return x[m].groupby(hour[m].dt.hour).mean()

        ax.plot(range(24), by_hour(hourly["p_engie"]), color=INK, linewidth=2.4, label="ENGIE forecast")
        ax.plot(range(24), by_hour(hourly[price_column(name, scenario)]), color=RAMP[-3], linewidth=2,
                label=f"LP + price response, {name}{' GW' if scenario == GRID else ''}")
        if comp is not None and f"gbm_delta_{name}GW" in comp:
            ax.plot(range(24), by_hour(comp[f"gbm_delta_{name}GW"]), color=ORANGE, linestyle="--",
                    linewidth=1.6, label=f"Previous emulator (gbm Δ), {name} GW")
        ax.set_title(str(a), loc="left", fontsize=11, color=INK)
        ax.set_xticks(range(0, 24, 3))
        ax.set_xlabel("Hour of day (local time)", fontsize=9, color=INK_2)
        style(ax)
    axes[0][0].set_ylabel("Mean day-ahead price (€/MWh)", fontsize=9, color=INK_2)
    axes[0][0].legend(frameon=False, fontsize=8)
    fig.suptitle(title, x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(out, dpi=150, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
