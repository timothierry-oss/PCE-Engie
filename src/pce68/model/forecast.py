"""ENGIE forecast (forecast_base_case.xlsx) as input of `impact.adjust_forecast` (stage 3) and of the LP.

CONFIDENTIAL ENGIE DATA: nothing produced from here goes to reports/ or to the repository; the scripts write
to data/processed/ (ignored by git).

File format (checked on 22/11/2026): one row per hour, 01/01/2027-31/12/2040, FechaLocal without time zone
(Madrid local time: 14 jumps of 2 h and 14 repeated hours = clock changes), PRECIO_ES in €/MWh and the rest
in mean MW of the hour.

Mapping to the model variables (ASSUMPTIONS, to be confirmed with ENGIE):

    demand             = -DEMANDA_ES           the forecast gives demand with a negative sign
    wind, solar_pv, solar_thermal, nuclear, combined_cycle = EOLICA_ES, SOLAR_PV_ES, SOLAR_TERM_ES,
                         NUCLEAR_ES, CCGT_ES
    hydro              = HIDRO_ES              (without FLUY_ES: this way the median resembles ESIOS's)
    cogeneration       = COGEN_ES              (without OTROS_ES, for the same reason)
    net_imports        = IMPORT_ES + EXPORT_ES EXPORT_ES is negative: gives the balance, like ESIOS 553
    pumped_generation  = P_BOMBEO_ES
    residual_demand    = demand - wind - solar_pv

Inputs the forecast does NOT have (pumped_consumption, gas, CO2): set to a constant, by default the median of
the training period. It is a strong assumption: the model cannot see changes in gas or CO2 between 2027 and
2040.

The forecast is hourly and the impact model was trained on quarter-hours: each hour is repeated over 4
quarter-hours (constant price within the hour, like OMIE's day-ahead market before 01/10/2025) and the result
is averaged back per hour.

Main limit: the forecast leaves the training domain (much more solar and wind, nuclear disappearing). Trees
extrapolate flat, the ridge linearly: `coverage` measures how many hours fall within the range seen.

Gas and energy mix: the forecast price p^E already carries ENGIE's own gas, CO2 and mix assumptions.
Changing the gas price in the z variables only changes how strongly the batteries move the price, not p^E
itself: it is NOT a gas scenario. A different gas or mix scenario needs another ENGIE forecast file (config
forecast.cases, `select_case`). No mix scenario is invented here.

Baseline (ASSUMPTION, open question to ENGIE): the forecast is assumed to contain no batteries, so it is the
0 GW world and X GW of a scenario means X GW installed in total (config forecast.baseline_assumption).

Storage implied by the forecast, B(t) (`implied_storage`, config forecast.embedded_storage). The hourly
balance of the file does not close: supply (every generation column, pumped-storage turbining P_BOMBEO_ES and
imports) minus demand and exports is sometimes negative, mostly in the evening, as if batteries were
discharging. Imports are counted as supply: otherwise imported energy would be read as a deficit. The deficit
(negative balance) is summed per day in GWh and averaged per year; divided by a battery duration it gives the
GW of batteries cycling once a day that would produce it. It is an UPPER BOUND (ASSUMPTION): the deficit may
also come from generation missing from the file, not only from storage. With B(t) > 0, a scenario of X GW
installed in total adds only X - B(t) GW (pce68.scenarios.added_by_month).

LIMIT of that mode: the price response g was learned on OMIE's curves of Oct 2025-Nov 2026, a market almost
without batteries. Applied to a forecast that already holds storage, it probably overstates the effect on the
price of each GW added (the curves it would act on are already flattened by B).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

TZ = "Europe/Madrid"
STEP = pd.Timedelta(minutes=15)
FILE_COLUMNS = ["FechaLocal", "PRECIO_ES", "NUCLEAR_ES", "CCGT_ES", "EOLICA_ES", "SOLAR_PV_ES",
                "SOLAR_TERM_ES", "HIDRO_ES", "FLUY_ES", "IMPORT_ES", "COGEN_ES", "OTROS_ES",
                "P_BOMBEO_ES", "DEMANDA_ES", "EXPORT_ES"]
# variables carrying real information in the forecast (the others are fixed): the ones checked in `coverage`
REAL_VARIABLES = ["p_engie", "demand", "wind", "solar_pv", "solar_thermal", "hydro", "nuclear",
                  "combined_cycle", "cogeneration", "net_imports", "pumped_generation"]


def read_forecast(path) -> tuple[pd.DataFrame, list[str]]:
    """Reads the Excel file and forces the columns to numbers. Returns (table, warnings on repaired values).

    A value with text (e.g. '-4011,2vsc' in EXPORT_ES) is repaired by dropping the text and reading the
    decimal comma: it is an assumption and a warning is issued. If it cannot be repaired it is left as NaN.
    """
    df = pd.read_excel(path)
    missing = set(FILE_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"columns missing in {path}: {sorted(missing)}")
    warnings = []
    for c in FILE_COLUMNS[1:]:
        n = pd.to_numeric(df[c], errors="coerce")
        bad = n.isna() & df[c].notna()
        if bad.any():
            text = (df.loc[bad, c].astype(str).str.replace(",", ".", regex=False)
                    .str.extract(r"(-?\d+(?:\.\d+)?)")[0])
            n.loc[bad] = pd.to_numeric(text, errors="coerce")
            for i in df.index[bad]:
                warnings.append(f"row {i + 2}, {c}: {df.at[i, c]!r} -> {n.at[i]}")
        df[c] = n
    return df[FILE_COLUMNS], warnings


def to_hourly(df: pd.DataFrame, gas: float, co2: float, pumped_consumption: float) -> pd.DataFrame:
    """Hourly forecast -> one row per hour with the columns `impact.variables` expects.

    Returns timestamp_utc, p_engie, the model's `fundamentals`, gas_mibgas_es and co2_eur_t.
    """
    local = df["FechaLocal"].dt.tz_localize(TZ, ambiguous="infer", nonexistent="shift_forward")
    h = pd.DataFrame({"timestamp_utc": local.dt.tz_convert("UTC"), "p_engie": df["PRECIO_ES"]})
    h["demand"] = -df["DEMANDA_ES"]
    h["wind"], h["solar_pv"], h["solar_thermal"] = df["EOLICA_ES"], df["SOLAR_PV_ES"], df["SOLAR_TERM_ES"]
    h["hydro"], h["nuclear"], h["combined_cycle"] = df["HIDRO_ES"], df["NUCLEAR_ES"], df["CCGT_ES"]
    h["cogeneration"] = df["COGEN_ES"]
    h["net_imports"] = df["IMPORT_ES"] + df["EXPORT_ES"]
    h["pumped_generation"] = df["P_BOMBEO_ES"]
    h["pumped_consumption"] = pumped_consumption
    h["residual_demand"] = h["demand"] - h["wind"] - h["solar_pv"]
    h["gas_mibgas_es"], h["co2_eur_t"] = gas, co2
    return h


def to_quarter_hours(df: pd.DataFrame, gas: float, co2: float, pumped_consumption: float) -> pd.DataFrame:
    """Like `to_hourly`, each hour repeated over 4 quarter-hours (the model was trained on quarter-hours)."""
    h = to_hourly(df, gas, co2, pumped_consumption)
    q = h.loc[h.index.repeat(4)].reset_index(drop=True)
    q["timestamp_utc"] = q["timestamp_utc"] + STEP * np.tile(np.arange(4), len(h))
    return q


def to_hours(result: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Averages the 4 quarter-hours of each (UTC) hour of `result` over `columns`."""
    hour = result["timestamp_utc"].dt.floor("h")
    return result.groupby(hour)[columns].mean().rename_axis("timestamp_utc").reset_index()


def coverage(forecast: pd.DataFrame, reference: pd.DataFrame) -> pd.DataFrame:
    """Per year: share (%) of hours outside the [min, max] range seen in `reference`, per variable.

    `forecast` and `reference` with the REAL_VARIABLES columns; `forecast` with timestamp_utc.
    `all_in_range_pct` is the share of hours with ALL the variables within range.
    """
    lo, hi = reference[REAL_VARIABLES].min(), reference[REAL_VARIABLES].max()
    outside = (forecast[REAL_VARIABLES] < lo) | (forecast[REAL_VARIABLES] > hi)
    year = forecast["timestamp_utc"].dt.tz_convert(TZ).dt.year.rename("year")
    table = 100 * outside.groupby(year).mean()
    table["all_in_range_pct"] = 100 * (~outside.any(axis=1)).groupby(year).mean()
    # combined cycles are almost always at 0 MW in the forecast and training never saw them below ~1.8 GW:
    # the indicator is also given without them, so as not to mix that regime change with the rest
    rest = outside.drop(columns="combined_cycle")
    table["all_in_range_excl_ccgt_pct"] = 100 * (~rest.any(axis=1)).groupby(year).mean()
    return table.round(1)


def training_reference(proc: Path, start: pd.Timestamp) -> pd.DataFrame:
    """Values seen in training, named as in REAL_VARIABLES (ranges for `coverage`)."""
    f = pd.read_parquet(proc / "fundamentals.parquet")
    f = f[f["timestamp_utc"] >= start]
    p = pd.read_parquet(proc / "omie_prices.parquet")
    p = p[p["timestamp_utc"] >= start]
    cols = [c for c in REAL_VARIABLES if c != "p_engie"]
    price = p["price_es"].rename("p_engie").reset_index(drop=True)
    return pd.concat([f[cols].reset_index(drop=True), price], axis=1)


def fixed_assumptions(proc: Path, start: pd.Timestamp, assumptions: dict,
                      end: pd.Timestamp | None = None) -> tuple[float, float, float]:
    """(gas €/MWh, CO2 €/t, pumped consumption MW) for the inputs the forecast does not have.

    Value from `assumptions` (config forecast.assumptions) or, if it is None, the median of the training
    period: from the day `start` (UTC) to the day `end` included, or to the end of the data if `end` is None.
    """
    fuels = pd.read_parquet(proc / "fuels.parquet")
    day = pd.to_datetime(fuels["day"])
    keep = day >= start.tz_localize(None)
    fund = pd.read_parquet(proc / "fundamentals.parquet")
    keep_fund = fund["timestamp_utc"] >= start
    if end is not None:
        keep &= day <= end.tz_localize(None)
        keep_fund &= fund["timestamp_utc"] < end + pd.Timedelta(days=1)
    fuels = fuels[keep]
    a = assumptions
    gas = a["gas_eur_mwh"] if a["gas_eur_mwh"] is not None else float(fuels["gas_mibgas_es"].median())
    co2 = a["co2_eur_t"] if a["co2_eur_t"] is not None else float(fuels["co2_eur_t"].median())
    pumping = (a["pumped_consumption_mw"] if a["pumped_consumption_mw"] is not None
               else float(fund.loc[keep_fund, "pumped_consumption"].median()))
    return float(gas), float(co2), float(pumping)


def select_case(forecast_cfg: dict, name: str | None = None) -> dict:
    """{name, file} of a forecast case from config forecast.cases (the first one if `name` is None)."""
    cases = forecast_cfg.get("cases") or []
    if not cases:
        raise ValueError("config forecast.cases is empty: add {name, file} for the ENGIE forecast")
    if name is None:
        return cases[0]
    for c in cases:
        if c["name"] == name:
            return c
    raise ValueError(f"unknown forecast case {name!r}; known: {[c['name'] for c in cases]}")


# Columns counted as supply in the hourly balance (generation, pumped-storage turbining and imports).
# DEMANDA_ES and EXPORT_ES are negative in the file: balance = sum(SUPPLY_COLUMNS) + DEMANDA_ES + EXPORT_ES.
SUPPLY_COLUMNS = ["NUCLEAR_ES", "CCGT_ES", "EOLICA_ES", "SOLAR_PV_ES", "SOLAR_TERM_ES", "HIDRO_ES", "FLUY_ES",
                  "COGEN_ES", "OTROS_ES", "P_BOMBEO_ES", "IMPORT_ES"]
EMBEDDED_MODES = ("none", "estimated", "manual")
IMPLIED_STORAGE_NOTE = ("UPPER BOUND (assumption): the deficit may also come from generation missing from "
                        "the forecast file, not only from batteries discharging.")


def hourly_balance(df: pd.DataFrame) -> pd.Series:
    """Supply - (demand + exports) of each hour of the forecast file, MW (see SUPPLY_COLUMNS)."""
    return df[SUPPLY_COLUMNS].sum(axis=1) + df["DEMANDA_ES"] + df["EXPORT_ES"]


def implied_storage(df: pd.DataFrame, durations_h=(2, 4), evening_hours=(18, 23)) -> pd.DataFrame:
    """Storage implied by the hours where the forecast's balance is negative, per year (see the header).

    `df`: forecast as returned by `read_forecast` (one row per local hour). Returns one row per year:
    deficit_gwh_day (mean over the days of the year of the daily sum of the deficit), evening_share_pct (share
    of the yearly deficit in the local hours `evening_hours`, both included; NaN without deficit),
    implied_gw_<d>h = deficit_gwh_day / d for each duration d (one cycle a day), and a note: it is an upper
    bound.
    """
    deficit_gwh = (-hourly_balance(df)).clip(lower=0) / 1000  # hourly rows: mean MW of the hour = MWh
    local = df["FechaLocal"]
    daily = deficit_gwh.groupby(local.dt.normalize()).sum()
    table = daily.groupby(daily.index.year).mean().rename("deficit_gwh_day").rename_axis("year").to_frame()
    year, hour = local.dt.year, local.dt.hour
    lo, hi = evening_hours
    evening = (hour >= lo) & (hour <= hi)
    total = deficit_gwh.groupby(year).sum()
    in_evening = deficit_gwh[evening].groupby(year[evening]).sum().reindex(total.index, fill_value=0.0)
    table["evening_share_pct"] = (100 * in_evening / total.where(total > 0)).to_numpy()
    for d in durations_h:
        table[f"implied_gw_{float(d):g}h"] = table["deficit_gwh_day"] / float(d)
    table["note"] = IMPLIED_STORAGE_NOTE
    return table.reset_index()


def embedded_storage_gw(mode: str, df: pd.DataFrame, duration_h: float, manual: dict | None = None,
                        evening_hours=(18, 23)) -> pd.Series:
    """GW of batteries assumed to be already in the forecast, per year of `df` (config embedded_storage).

    "none" -> 0; "estimated" -> `implied_storage` for `duration_h`; "manual" -> the values given per year
    (a year left at null stops with a message: the value is to be provided).
    """
    years = sorted(int(y) for y in df["FechaLocal"].dt.year.unique())
    if mode == "none":
        return pd.Series(0.0, index=years, name="embedded_gw")
    if mode == "estimated":
        t = implied_storage(df, (duration_h,), evening_hours).set_index("year")
        return t[f"implied_gw_{float(duration_h):g}h"].reindex(years).rename("embedded_gw")
    if mode == "manual":
        values = {int(y): v for y, v in (manual or {}).items()}
        missing = [y for y in years if values.get(y) is None]
        if missing:
            raise ValueError(f"forecast.embedded_storage.manual has no value for {missing} "
                             "(A FOURNIR (ENGIE))")
        out = pd.Series([float(values[y]) for y in years], index=years, name="embedded_gw")
        if (out < 0).any():
            raise ValueError("embedded storage cannot be negative")
        return out
    raise ValueError(f"unknown embedded storage mode {mode!r}: expected one of {EMBEDDED_MODES}")
