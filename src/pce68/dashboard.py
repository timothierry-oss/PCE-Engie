"""Data layer of the results app (app/main.py): reads the outputs of scripts 08 and 13 to 16, never writes.

Everything here is plain pandas, without Streamlit, so that it can be tested (tests/test_dashboard.py) and
reused in a notebook. The app only adds widgets and charts on top.

Sources (paths from config/base.yaml, relative to the project root):

* the 24 variants of the uncertainty grid, one folder each (config uncertainty.runs), read with
  pce68.uncertainty.load_runs; if no finished variant is found, data/processed/uncertainty/all_variants.csv
  (same rows, written by scripts/16_uncertainty.py);
* the hourly prices of one variant: <runs>/<variant>/forecast_lp.parquet (p_engie, lp_<X>GW,
  net_charge_mw_<X>);
* the training-domain coverage per year: <runs>/<variant>/coverage.csv;
* the summary tables of scripts/16_uncertainty.py (route A against route B, robust conclusions, precision);
* the 2026 back-test on OMIE's curves: data/processed/panel_bess_*.parquet and reports/grid/ (public data).

CONFIDENTIAL: everything derived from the ENGIE forecast stays on the computer that runs the app. The app
reads data/ at run time and holds no figure in its code; it must not be deployed online
(.streamlit/config.toml binds it to localhost).

ASSUMPTIONS of the profitability view (the same as pce68.economics, recalled in the app):
* the fleet stays at X GW over the whole life of the MW (constant GW grid of scripts/14_lp_forecast.py);
* revenues are day-ahead arbitrage only, and stop at the end of the forecast (2040) unless a revenue after the
  forecast is given;
* discount rate, lifetime and degradation are entered by the user; their defaults come from config
  economics.calculation_grid (CALCULATION ASSUMPTIONS, not data). No cost is ever filled by default.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from pce68.economics import break_even_gw, marginal_revenue, max_supportable_cost, npv_1mw, pv_cost
from pce68.uncertainty import DONE, FACTORS, REVENUE, is_central, load_runs, variant_name
from pce68.units import gw_label

TZ = "Europe/Madrid"

# Metrics of the annual summaries (script 14) offered in the app: column -> (label, unit)
METRICS = {
    REVENUE: ("Revenue per MW added (equilibrium)", "k€/MW/year"),
    "revenue_price_taker_keur_mw_year": ("Revenue per MW, price taker (no own impact)", "k€/MW/year"),
    "revenue_vs_price_taker_pct": ("Revenue lost to the fleet's own impact", "% vs price taker"),
    "spread_lp": ("Daily spread with the fleet", "€/MWh"),
    "spread_change_pct": ("Change of the daily spread", "% vs forecast"),
    "price_lp": ("Mean price with the fleet", "€/MWh"),
    "price_change_pct": ("Change of the mean price", "% vs forecast"),
    "cycles_per_day": ("Cycles per day", "cycles/day"),
}

# Labels of the factors of the uncertainty grid, for the app
FACTOR_LABELS = {
    "embedded_storage": "Batteries already in the ENGIE forecast (B)",
    "damping": "Market reaction kept (α)",
    "duration_h": "Battery duration",
    "horizon": "Foresight of the fleet",
}
LEVEL_LABELS = {
    "embedded_storage": {"none": "none (assumed)", "estimated": "estimated upper bound"},
    "damping": {1.0: "100 % (curves as they are)", 0.75: "75 %", 0.5: "50 %"},
    "horizon": {"month": "perfect over the month", "day": "day by day"},
}


def level_label(factor: str, level) -> str:
    """Readable label of a level of a factor (e.g. damping 0.75 -> '75 %', duration 2 -> '2 h')."""
    if factor == "duration_h":
        return f"{float(level):g} h"
    key = float(level) if factor == "damping" else level
    return LEVEL_LABELS.get(factor, {}).get(key, str(level))


def load_config(root: Path) -> dict:
    """config/base.yaml as a dict."""
    return yaml.safe_load((root / "config" / "base.yaml").read_text(encoding="utf-8"))


def runs_path(root: Path, cfg: dict) -> Path:
    """Folder of the uncertainty variants (config uncertainty.runs)."""
    return root / cfg["uncertainty"]["runs"]


def load_variants(root: Path, cfg: dict) -> tuple[pd.DataFrame, str]:
    """Annual summaries of every variant, with the factors and gw columns; and where they were read from.

    Raises FileNotFoundError with a clear message if neither the runs nor all_variants.csv exist.
    """
    runs = runs_path(root, cfg)
    try:
        df = load_runs(runs)
        source = str(runs.relative_to(root))
    except FileNotFoundError:
        path = root / cfg["uncertainty"]["output"] / "all_variants.csv"
        if not path.exists():
            raise FileNotFoundError(
                f"no results found: neither finished variants in {runs.relative_to(root)} nor "
                f"{path.relative_to(root)}. Run `make uncertainty` (or scripts/run_uncertainty.py then "
                "scripts/16_uncertainty.py) first."
            ) from None
        df = pd.read_csv(path)
        df["gw"] = df["fleet"].astype(float)
        source = str(path.relative_to(root))
    df["damping"] = df["damping"].astype(float)
    df["duration_h"] = df["duration_h"].astype(float)
    df["year"] = df["year"].astype(int)
    return df, source


def run_info(root: Path, cfg: dict) -> pd.DataFrame:
    """One row per finished variant: name, finished (date), seconds, commit (from done.json)."""
    rows = []
    runs = runs_path(root, cfg)
    for sub in sorted(p for p in runs.iterdir() if p.is_dir()) if runs.exists() else []:
        if (sub / DONE).exists():
            d = json.loads((sub / DONE).read_text(encoding="utf-8"))
            rows.append(
                {
                    "variant": sub.name,
                    "finished": d.get("finished"),
                    "seconds": d.get("seconds"),
                    "commit": d.get("commit"),
                }
            )
    return pd.DataFrame(rows, columns=["variant", "finished", "seconds", "commit"])


# Order of the levels in the app: the working assumption first
LEVEL_ORDER = {"embedded_storage": ["none", "estimated"], "horizon": ["month", "day"]}


def levels(df: pd.DataFrame) -> dict:
    """Levels of each factor present in the results: working assumption first, damping from the largest."""
    out = {}
    for f in FACTORS:
        vals = df[f].dropna().unique().tolist()
        order = LEVEL_ORDER.get(f, [])
        out[f] = (
            sorted(vals, key=lambda v: (order.index(v) if v in order else len(order), v), reverse=False)
            if order
            else sorted(vals, reverse=(f == "damping"))
        )
    return out


def readable_status(status: str) -> str:
    """Status of a conclusion of scripts/16_uncertainty.py with the factor names spelt out."""
    text = status.replace("depends on mainly", "depends mainly on")
    for f, label in FACTOR_LABELS.items():
        text = text.replace(f, label)
    return text[:1].upper() + text[1:]


def select(df: pd.DataFrame, scenario: dict) -> pd.DataFrame:
    """Rows of one variant (scenario = {factor: level} for every factor)."""
    return df[is_central(df, scenario)].copy()


def scenario_label(scenario: dict) -> str:
    """Short readable label of a scenario, e.g. 'B none · α 100 % · 2 h · month'."""
    return (
        f"B {scenario['embedded_storage']} · α {float(scenario['damping']):.0%} · "
        f"{float(scenario['duration_h']):g} h · {scenario['horizon']}"
    )


def scenario_name(scenario: dict) -> str:
    """Folder name of a variant, e.g. b-none_a1_2h_month."""
    return variant_name(
        scenario["embedded_storage"], scenario["damping"], scenario["duration_h"], scenario["horizon"]
    )


def coverage(root: Path, cfg: dict, df: pd.DataFrame | None = None) -> pd.Series:
    """Share of the hours of each year inside the training domain, excluding CCGT (%), indexed by year.

    Read from the coverage.csv of the first variant that has one (it depends only on the forecast);
    otherwise from the all_in_range_excl_ccgt_pct column of `df` when present. Empty if neither exists.
    """
    runs = runs_path(root, cfg)
    for path in sorted(runs.glob("*/coverage.csv")) if runs.exists() else []:
        c = pd.read_csv(path)
        return c.set_index("year")["all_in_range_excl_ccgt_pct"].astype(float)
    if df is not None and "all_in_range_excl_ccgt_pct" in df:
        return df.groupby("year")["all_in_range_excl_ccgt_pct"].first().astype(float)
    return pd.Series(dtype=float)


def extrapolation_years(cov: pd.Series, threshold_pct: float) -> list[int]:
    """Years whose coverage is below the threshold (shaded 'extrapolation' in the app, as in script 16)."""
    return sorted(int(y) for y, v in cov.items() if np.isfinite(v) and v < threshold_pct)


def revenue_curves(rows: pd.DataFrame) -> pd.DataFrame:
    """Average and marginal revenue per MW for one variant, per year and GW (k€/MW/year).

    Marginal revenue as in pce68.economics.marginal_revenue: from 0 GW, or with batteries already in the
    forecast from B(t), where a MW earns the price-taker revenue. Rows not computed (X <= B) are dropped.
    """
    out = []
    for year, g in rows.groupby("year"):
        base = float(g["embedded_gw"].iloc[0]) if "embedded_gw" in g else 0.0
        base_rev = float(g["revenue_price_taker_keur_mw_year"].iloc[0]) if base > 0 else 0.0
        ok = g[np.isfinite(g[REVENUE]) & (g["gw"] > base + 1e-9)].sort_values("gw")
        if ok.empty:
            continue
        m = marginal_revenue(ok["gw"], ok[REVENUE], base, base_rev)
        out.append(
            pd.DataFrame(
                {
                    "year": int(year),
                    "gw": ok["gw"].to_numpy(),
                    "average": ok[REVENUE].to_numpy(),
                    "marginal": m["marginal_revenue"].to_numpy(),
                    "segment": [f"{a:g}-{b:g} GW" for a, b in zip(m["gw_from"], m["gw_to"], strict=True)],
                }
            )
        )
    if not out:
        return pd.DataFrame(columns=["year", "gw", "average", "marginal", "segment"])
    return pd.concat(out, ignore_index=True)


def band(df: pd.DataFrame, column: str, duration_h: float) -> pd.DataFrame:
    """Minimum and maximum of `column` over the variants of one duration, per year and GW (NaN ignored)."""
    d = df[df["duration_h"] == float(duration_h)]
    g = d.groupby(["year", "gw"])[column]
    return pd.DataFrame({"min": g.min(), "max": g.max(), "variants": g.count()}).reset_index()


def supportable_by_gw(
    rows: pd.DataFrame,
    install_year: int,
    rate: float,
    lifetime: int,
    degradation: float,
    revenue_after_eur_mw_day: float | None = None,
) -> pd.DataFrame:
    """Maximum supportable cost of 1 MW commissioned in `install_year`, per GW, for one variant (k€/MW).

    pce68.economics.max_supportable_cost on the revenue per MW at a constant fleet of X GW. NaN when a year of
    the life is not computed. Columns gw, max_supportable_cost_keur_mw, years_covered, truncated.
    """
    out = []
    for gw, g in rows.groupby("gw"):
        rev = g.set_index("year")[REVENUE].to_dict()
        v, n = max_supportable_cost(
            int(install_year), rev, float(rate), int(lifetime), float(degradation), revenue_after_eur_mw_day
        )
        out.append(
            {
                "gw": float(gw),
                "max_supportable_cost_keur_mw": v,
                "years_covered": n,
                "truncated": bool(np.isfinite(v)) and n < int(lifetime),
            }
        )
    return pd.DataFrame(out, columns=["gw", "max_supportable_cost_keur_mw", "years_covered", "truncated"])


def supportable_band(
    df: pd.DataFrame,
    duration_h: float,
    install_year: int,
    rate: float,
    lifetime: int,
    degradation: float,
    revenue_after_eur_mw_day: float | None = None,
) -> pd.DataFrame:
    """Min and max of the maximum supportable cost over the variants of one duration, per GW."""
    parts = []
    for _, g in df[df["duration_h"] == float(duration_h)].groupby("name"):
        parts.append(
            supportable_by_gw(g, install_year, rate, lifetime, degradation, revenue_after_eur_mw_day)
        )
    if not parts:
        return pd.DataFrame(columns=["gw", "min", "max", "variants"])
    s = pd.concat(parts).groupby("gw")["max_supportable_cost_keur_mw"]
    return pd.DataFrame({"min": s.min(), "max": s.max(), "variants": s.count()}).reset_index()


def break_even_fleet(sup: pd.DataFrame, cost_keur_mw: float) -> tuple[float, str]:
    """GW installed beyond which 1 MW no longer covers `cost_keur_mw` (pce68.economics.break_even_gw)."""
    ok = sup[np.isfinite(sup["max_supportable_cost_keur_mw"])]
    if ok.empty:
        return float("nan"), "not computed"
    return break_even_gw(ok["gw"], ok["max_supportable_cost_keur_mw"], cost_keur_mw)


def build_now_or_wait(
    rows: pd.DataFrame,
    gw: float,
    install_years,
    rate: float,
    lifetime: int,
    degradation: float,
    reference_year: int,
    capex_eur_kw: float | None = None,
    fixed_om_eur_kw_year: float | None = None,
    revenue_after_eur_mw_day: float | None = None,
) -> pd.DataFrame:
    """Value of 1 MW commissioned in each year at a constant fleet of `gw` GW, discounted to `reference_year`.

    Without costs: the maximum supportable cost (present value of the revenues). With capex and fixed O&M: the
    NPV (pce68.economics.npv_1mw). Years whose life holds a year not computed are NaN.
    """
    g = rows[rows["gw"] == float(gw)]
    rev = g.set_index("year")[REVENUE].to_dict()
    out = []
    for year in install_years:
        sup, n = max_supportable_cost(int(year), rev, rate, lifetime, degradation, revenue_after_eur_mw_day)
        row = {
            "install_year": int(year),
            "years_covered": n,
            "max_supportable_cost_keur_mw": sup,
            "max_supportable_cost_ref_keur_mw": sup / (1 + rate) ** (int(year) - int(reference_year)),
        }
        if capex_eur_kw is not None and fixed_om_eur_kw_year is not None and np.isfinite(sup):
            clean = {int(y): float(v) for y, v in rev.items() if np.isfinite(v)}
            npv, _ = npv_1mw(
                int(year),
                clean,
                capex_eur_kw,
                fixed_om_eur_kw_year,
                rate,
                lifetime,
                degradation,
                revenue_after_eur_mw_day,
                reference_year,
            )
            row["npv_ref_keur_mw"] = npv
        out.append(row)
    return pd.DataFrame(out)


def total_cost(capex_eur_kw: float, fixed_om_eur_kw_year: float, rate: float, lifetime: int) -> float:
    """Capex + present value of the fixed O&M (k€/MW), comparable to the maximum supportable cost."""
    return pv_cost(capex_eur_kw, fixed_om_eur_kw_year, rate, lifetime)


# ---------------------------------------------------------------- hourly prices of one variant (route B)


def hourly_path(root: Path, cfg: dict, scenario: dict) -> Path:
    """forecast_lp.parquet of a variant."""
    return runs_path(root, cfg) / scenario_name(scenario) / "forecast_lp.parquet"


def load_hourly(path: Path) -> pd.DataFrame:
    """Hourly prices of a variant, with local time columns (Europe/Madrid): date, hour, month, year, "
    "season."""
    h = pd.read_parquet(path)
    local = h["timestamp_utc"].dt.tz_convert(TZ)
    h["local_time"] = local
    h["date"] = local.dt.date
    h["hour"] = local.dt.hour
    h["month"] = local.dt.month
    h["year"] = local.dt.year
    h["season"] = h["month"].map(
        {
            12: "DJF",
            1: "DJF",
            2: "DJF",
            3: "MAM",
            4: "MAM",
            5: "MAM",
            6: "JJA",
            7: "JJA",
            8: "JJA",
            9: "SON",
            10: "SON",
            11: "SON",
        }
    )
    return h


def fleets_in(hourly: pd.DataFrame) -> list[float]:
    """GW of the fleets present in an hourly table (lp_<X>GW columns), sorted."""
    return sorted(float(c[3:-2]) for c in hourly.columns if c.startswith("lp_") and c.endswith("GW"))


def price_columns(gw: float) -> tuple[str, str]:
    """Columns of the price with the fleet and of the fleet's net power (MW, + charging) for X GW."""
    label = gw_label(gw)
    return f"lp_{label}GW", f"net_charge_mw_{label}"


def mean_profile(hourly: pd.DataFrame, gw: float, base: str = "p_engie") -> pd.DataFrame:
    """Mean price by local hour of the day, without and with the fleet, and the fleet's mean net power (MW).

    `hourly` is already filtered (year, season...). Hours where the fleet is not computed (NaN) are dropped.
    """
    price, power = price_columns(gw)
    d = hourly[np.isfinite(hourly[price])]
    g = d.groupby("hour")
    return pd.DataFrame(
        {"without": g[base].mean(), "with": g[price].mean(), "net_mw": g[power].mean()}
    ).reset_index()


def day_profile(hourly: pd.DataFrame, day, gw: float, base: str = "p_engie") -> pd.DataFrame:
    """Prices of one local day without and with the fleet, and the fleet's net power (MW, + charging)."""
    price, power = price_columns(gw)
    d = hourly[hourly["date"] == day]
    return pd.DataFrame(
        {
            "local_time": d["local_time"].dt.tz_localize(None),
            "hour": d["hour"],
            "without": d[base],
            "with": d[price],
            "net_mw": d[power],
        }
    ).reset_index(drop=True)


def daily_spread(prices: pd.Series, hours: int = 2) -> float:
    """Mean of the `hours` highest prices minus mean of the `hours` lowest (hourly prices of one day)."""
    p = np.sort(np.asarray(prices, float)[np.isfinite(prices)])
    if len(p) < 2 * hours:
        return float("nan")
    return float(p[-hours:].mean() - p[:hours].mean())


# ---------------------------------------------------------------- 2026 back-test on the curves (public)


def panel_paths(root: Path) -> list[Path]:
    """Grid panels of scripts/08_simulate_grid.py, most recent period first."""
    return sorted((root / "data" / "processed").glob("panel_bess_*.parquet"), reverse=True)


def load_panel(path: Path) -> pd.DataFrame:
    """Grid panel with local time and local date (quarter-hours since 01/10/2025)."""
    p = pd.read_parquet(path)
    p["local_time"] = p["timestamp_utc"].dt.tz_convert(TZ).dt.tz_localize(None)
    return p


def panel_day(panel: pd.DataFrame, day: str, gw: float) -> pd.DataFrame:
    """One day of the panel at X GW: base price (published), price with the fleet, fleet MW (+ charging)."""
    d = panel[(panel["day"].astype(str) == str(day)) & (panel["gw"] == float(gw))]
    return pd.DataFrame(
        {
            "local_time": d["local_time"],
            "without": d["base_price"],
            "with": d["fleet_price"],
            "net_mw": d["fleet_mw"],
        }
    ).reset_index(drop=True)
