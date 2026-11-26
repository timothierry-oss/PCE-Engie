"""Aggregate supply and demand curves of OMIE's day-ahead market (curva_pbc).

Every day OMIE publishes curva_pbc_YYYYMMDD.1, with one line per step of the curve:

    OMIE - Mercado de electricidad;Fecha Emision :14/05/2025 - 13:30;;15/05/2025;...

    Periodo;Fecha;Pais;Unidad;Tipo Oferta;Potencia;Precio;Ofertada (O)/Casada (C);Tipologia;
    1;15/05/2025;MI;;V;9,5;-500,00;O;S;
    1;15/05/2025;MI;;C;6,8;1.500,00;O;S;

How the columns are read (the reading follows from the format; scripts/03_validate_curves.py checks it
against the price OMIE published):

* Tipo Oferta: V = sale (supply curve), C = purchase (demand curve).
* Potencia in MW and Precio in €/MWh, with decimal comma and thousands dot ("1.991,1").
* O = offered, C = matched (casada). Matched rows repeat part of the offered ones. Kept: the O rows, the
  interconnection flows and, for complex bids, also the matched rows (column `matched`), because
  `prices` needs them (see assumptions).
* Tipologia (bid type): S = simple bid; C01, C02, ... = bids with complex conditions (the algorithm can
  accept or reject them as a whole, they do not follow the curve); "Imp XX" / "Exp XX" = interconnection
  flow already matched (not just another bid). Their MW are real: with them the crossing falls on the
  published price.
* Periodo: a number (1, 2, ...) in hourly files; in quarter-hour files (from 01/10/2025) a label HxQy,
  hour x and quarter y (H1Q1 ... H24Q4), which is period (x - 1) * 4 + y (checked on
  curva_pbc_20260913.1: 96 labels, H1Q1 to H24Q4).
* Pais: MI = Iberian market. If Spain and Portugal clear at different prices, that period has no MI
  curve but an ES curve and a PT curve, each with its interconnection flow (e.g. "Exp ES" in the ES
  curve). ES is used if it exists, MI otherwise; PT is dropped.

The UTC time is computed as in pce68.data.omie: local midnight plus the duration of the periods, so clock
changes and the switch to quarter-hours come out right.

Assumptions of `prices` (open to review):

* Matched interconnection flows (Imp/Exp) stay fixed: they do not react to the new price. With a large
  battery fleet this is a simplification.
* Extra demand (battery charging) enters as a purchase at the maximum price and extra supply (discharging)
  as a sale at the minimum price: they are always matched.
* Complex bids (complex_bids="matched", the default): they enter only for the volume OMIE's algorithm
  matched, at their price; simple bids for all the offered volume. It is the construction that reproduces
  the published price (max |diff|; periods within 0.01 €/MWh):
      15/05/2025 (hourly)        0.98 €/MWh; 17/24   (same as without complex bids)
      02/09/2026 (quarter-hour)  1.23 €/MWh; 82/96   (without complex bids: 103 €/MWh; offered: 51)
      13/09/2026 (quarter-hour)  1.38 €/MWh; 84/96   (without complex bids: 15 €/MWh; offered: 45)
  With batteries, the matched volume of complex bids stays fixed, like the other bids.
  "offered" uses every offered volume (simple and complex) and "excluded" ignores complex bids.
* The curve is the one of the Spanish price: with market splitting the ES-PT flow stays fixed, like the
  other flows.
* Old files (up to March 2025: header "Hora" and NO bid-type column; 16/03/2025 is still old, 01/04/2025
  is not): complex bids and flows cannot be told apart. Up to 13 GW of sales offered below the price are
  not matched (rejected complex bids), and with every offered volume the crossing falls 10 to 100 €/MWh
  below the published price. The matched volume is used inside the matched zone and the offered volume
  outside (see _curve_without_bid_type); `complex_bids` changes nothing on these days. Checked (max |diff|;
  periods within 0.01 €/MWh):
      17/01/2024 0.10; 22/24    17/07/2024 0.54; 21/24    16/03/2025 2.75; 18/24
  Limit: above the matched price, complex bids that might be rejected enter too, so the supply met by the
  batteries' charging may be somewhat overestimated.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from pce68.data import versions

TZ = "Europe/Madrid"
# a corrected day is republished as .2, .3...: see pce68.data.versions
URL = "https://www.omie.es/es/file-download?parents=curva_pbc&filename=curva_pbc_{day:%Y%m%d}.{version}"
PRICE_MIN = -500.0
PRICE_MAX = 4000.0
_INFINITE = 1e6  # for matched flows, which do not depend on the price
COMPLEX_BIDS = ("matched", "offered", "excluded")


def file_name(day: date, version: int = 1) -> str:
    return f"curva_pbc_{day:%Y%m%d}.{version}"


def local_file(folder: Path, day: date) -> Path | None:
    """Raw curva_pbc of the day in `folder`, in its highest version, or None if missing."""
    return versions.latest(folder, f"curva_pbc_{day:%Y%m%d}")


def _is_data(line: str) -> bool:
    return line[:1].isdigit() or (line[:1] == "H" and line[1:2].isdigit())


def _period_number(p: pd.Series) -> pd.Series:
    """'7' (hourly) or 'H2Q3' (quarter-hour: hour 2, quarter 3, i.e. period 7) -> number."""
    hq = p.str.extract(r"^H(\d+)Q([1-4])$").astype(float)
    num = (hq[0] - 1) * 4 + hq[1]
    num = num.fillna(pd.to_numeric(p, errors="coerce"))
    if num.isna().any():
        raise ValueError(f"unrecognised periods: {sorted(p[num.isna()].unique())[:5]}")
    return num.astype(int)


def parse_curves(text: str) -> pd.DataFrame:
    """Turns a curva_pbc into the curve steps of each period.

    Returns timestamp_utc, resolution_min, side ("supply" or "demand"), price (€/MWh), mw, bid_type and
    matched, with one step per (period, side, price, bid_type, matched). Kept: the offered rows, the matched
    interconnection flows and the matched rows of complex bids, from the period's ES curve if there is one,
    the MI curve otherwise.
    """
    lines = [ln for ln in text.splitlines() if _is_data(ln)]
    if not lines:
        raise ValueError("curva_pbc file without data")
    df = pd.read_csv(
        io.StringIO("\n".join(lines)),
        sep=";",
        header=None,
        usecols=range(9),
        names=["period", "date", "country", "unit", "kind", "mw", "price", "oc", "bid_type"],
        decimal=",",
        thousands=".",
        dtype={"period": str, "date": str, "country": str, "kind": str, "oc": str, "bid_type": str},
    )
    df["period"] = _period_number(df["period"].str.strip())
    dates = df["date"].unique()
    if len(dates) != 1:
        raise ValueError("a curva_pbc must hold a single day")

    day = pd.to_datetime(dates[0], format="%d/%m/%Y")
    start = day.tz_localize(TZ)
    end = (day + pd.Timedelta(days=1)).tz_localize(TZ)  # days of 23, 24 or 25 h
    day_hours = (end.tz_convert("UTC") - start.tz_convert("UTC")) / pd.Timedelta(hours=1)
    n = int(df["period"].max())
    resolution = 60.0 * day_hours / n
    if resolution not in (15.0, 60.0):
        raise ValueError(f"{day:%Y-%m-%d}: {n} periods do not fit a {day_hours:g} h day")

    # ES where Spain clears on its own; MI where the market is one; never PT
    with_es = df.loc[df["country"] == "ES", "period"].unique()
    df = df[np.where(df["period"].isin(with_es), df["country"] == "ES", df["country"] == "MI")]

    bid_type = df["bid_type"].fillna("").str.strip()
    if not bid_type.astype(bool).any():
        curve = _curve_without_bid_type(df)
        return _with_time(curve, start, resolution)
    flow = bid_type.str.startswith(("Imp", "Exp"))
    matched_complex = (df["oc"] == "C") & bid_type.str.fullmatch(r"C\d+")
    df = df.loc[(df["oc"] == "O") | flow | matched_complex].assign(
        bid_type=bid_type,
        matched=lambda d: d["oc"] == "C",
        side=lambda d: np.where(d["kind"] == "C", "demand", "supply"),
    )
    keys = ["period", "side", "price", "bid_type", "matched"]
    curve = df.groupby(keys, as_index=False)["mw"].sum()
    return _with_time(curve, start, resolution)


def _with_time(curve: pd.DataFrame, start: pd.Timestamp, resolution: float) -> pd.DataFrame:
    t0 = start.tz_convert("UTC")
    curve.insert(0, "timestamp_utc", t0 + pd.to_timedelta((curve["period"] - 1) * resolution, unit="min"))
    curve["resolution_min"] = int(resolution)
    return curve.drop(columns="period").sort_values(["timestamp_utc", "side", "price"], ignore_index=True)


def _curve_without_bid_type(df: pd.DataFrame) -> pd.DataFrame:
    """Curve of an old file, without bid-type column (see the module's assumptions).

    Per (period, side, price): inside the matched zone (sales priced below the most expensive matched sale;
    purchases priced above the cheapest matched purchase) only the matched volume counts; at that limit
    price and beyond, max(offered, matched), i.e. the offered volume. Rejected complex bids, which cannot be
    identified, thus do not enter below the price.
    """
    df = df.assign(side=np.where(df["kind"] == "C", "demand", "supply"))
    vol = (df.pivot_table(index=["period", "side", "price"], columns="oc", values="mw",
                          aggfunc="sum", fill_value=0.0)
           .reindex(columns=["O", "C"], fill_value=0.0).reset_index())
    matched = vol[vol["C"] > 0]
    lim = pd.concat([
        matched[matched["side"] == "supply"].groupby("period")["price"].max().rename("supply"),
        matched[matched["side"] == "demand"].groupby("period")["price"].min().rename("demand"),
    ], axis=1)
    lim_supply = vol["period"].map(lim["supply"]).fillna(-np.inf).to_numpy()
    lim_demand = vol["period"].map(lim["demand"]).fillna(np.inf).to_numpy()
    is_supply = (vol["side"] == "supply").to_numpy()
    p = vol["price"].to_numpy(float)
    inside = np.where(is_supply, p < lim_supply, p > lim_demand)
    vol["mw"] = np.where(inside, vol["C"], np.maximum(vol["O"], vol["C"]))
    vol["bid_type"] = ""
    vol["matched"] = inside
    cols = ["period", "side", "price", "bid_type", "matched", "mw"]
    return vol.loc[vol["mw"] > 0, cols].reset_index(drop=True)


def load(folder: Path, days: list[date] | None = None) -> pd.DataFrame:
    """Joins the curves_YYYYMMDD.parquet files of `folder` (or only those of `days`)."""
    files = sorted(folder.glob("curves_*.parquet"))
    if days is not None:
        wanted = {f"curves_{d:%Y%m%d}.parquet" for d in days}
        files = [f for f in files if f.name in wanted]
    if not files:
        raise FileNotFoundError(f"no curves in {folder}")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def clearing_price(
    p_supply: np.ndarray, q_supply: np.ndarray, p_demand: np.ndarray, q_demand: np.ndarray
) -> float:
    """Price at which a stepped supply curve and a stepped demand curve cross.

    It is the lowest price p such that the supply priced <= p covers all the demand willing to pay strictly
    more than p. If the crossing falls on a partly matched demand step (or supply step), that step sets the
    price. If supply falls short, the highest demand bid sets the price, and the result is bounded to
    [PRICE_MIN, PRICE_MAX].
    """
    p_supply, q_supply = np.asarray(p_supply, float), np.asarray(q_supply, float)
    p_demand, q_demand = np.asarray(p_demand, float), np.asarray(q_demand, float)
    candidates = np.unique(np.concatenate([p_supply, p_demand]))

    order = np.argsort(p_supply, kind="stable")
    cum_supply = np.concatenate([[0.0], np.cumsum(q_supply[order])])
    supply = cum_supply[np.searchsorted(p_supply[order], candidates, side="right")]

    order = np.argsort(p_demand, kind="stable")
    cum_demand = np.concatenate([[0.0], np.cumsum(q_demand[order])])
    # demand paying strictly more than each candidate
    demand = cum_demand[-1] - cum_demand[np.searchsorted(p_demand[order], candidates, side="right")]

    covers = np.flatnonzero(supply >= demand - 1e-6)  # never empty: at the highest price no demand is left
    return float(np.clip(candidates[covers[0]], PRICE_MIN, PRICE_MAX))


@dataclass
class PreparedCurves:
    """Steps of each period ready for `clearing_price`, without pandas.

    They are prepared once (`prepare`, `prepare_days`) and then the price of each period is recomputed only
    where the batteries' power changes: the price of a period only depends on its own delta. `supply[i]`
    and `demand[i]` are (prices, MW) of period i, with matched flows already placed at the price extremes.
    """

    periods: pd.DataFrame  # timestamp_utc, resolution_min, in time order
    supply: list[tuple[np.ndarray, np.ndarray]]
    demand: list[tuple[np.ndarray, np.ndarray]]

    def prices(self, delta_mw: np.ndarray | None = None, indices=None) -> np.ndarray:
        """Price of each period (or of those in `indices`) with `delta_mw` (positive = extra demand)."""
        idx = range(len(self.supply)) if indices is None else indices
        out = np.empty(len(idx))
        for k, i in enumerate(idx):
            (p_s, q_s), (p_d, q_d) = self.supply[i], self.demand[i]
            extra = 0.0 if delta_mw is None else float(delta_mw[i])
            if extra > 0:
                p_d, q_d = np.append(p_d, PRICE_MAX), np.append(q_d, extra)
            elif extra < 0:
                p_s, q_s = np.append(p_s, PRICE_MIN), np.append(q_s, -extra)
            out[k] = clearing_price(p_s, q_s, p_d, q_d)
        return out


def prepare(curves: pd.DataFrame, complex_bids: str = "matched") -> PreparedCurves:
    """Prepares the curves of `parse_curves` (or `load`); `complex_bids` as in `prices`."""
    is_complex = curves["bid_type"].str.fullmatch(r"C\d+")
    if complex_bids == "matched":
        curves = curves[~is_complex | curves["matched"]]
    elif complex_bids == "offered":
        curves = curves[~is_complex | ~curves["matched"]]
    elif complex_bids == "excluded":
        curves = curves[~is_complex]
    else:
        raise ValueError(f"complex_bids must be one of {COMPLEX_BIDS}, not {complex_bids!r}")

    # everything vectorised over the day and then split by period (much faster than a groupby)
    curves = curves.sort_values("timestamp_utc", kind="stable")
    is_supply = (curves["side"] == "supply").to_numpy()
    bid_type = curves["bid_type"]
    price = curves["price"].to_numpy(float)
    price = np.where(is_supply & bid_type.str.startswith("Imp").to_numpy(), -_INFINITE, price)
    price = np.where(~is_supply & bid_type.str.startswith("Exp").to_numpy(), _INFINITE, price)
    mw = curves["mw"].to_numpy(float)
    ts = pd.to_datetime(curves["timestamp_utc"], utc=True).dt.tz_localize(None).to_numpy("datetime64[ns]")
    cuts = np.flatnonzero(ts[1:] != ts[:-1]) + 1

    supply, demand = [], []
    for g in np.split(np.arange(len(ts)), cuts):
        s, d = g[is_supply[g]], g[~is_supply[g]]
        supply.append((price[s], mw[s]))
        demand.append((price[d], mw[d]))
    starts = np.concatenate([[0], cuts]) if len(ts) else np.array([], int)
    table = curves.iloc[starts][["timestamp_utc", "resolution_min"]].reset_index(drop=True)
    return PreparedCurves(table, supply, demand)


def prepare_days(folder: Path, days: list[date], complex_bids: str = "matched") -> PreparedCurves:
    """Like `prepare(load(folder, days))`, but day by day: never holds all the raw curves in memory."""
    parts = []
    for d in sorted(days):
        path = folder / f"curves_{d:%Y%m%d}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"no curves for {d} in {folder}")
        parts.append(prepare(pd.read_parquet(path), complex_bids))
    return PreparedCurves(
        pd.concat([p.periods for p in parts], ignore_index=True),
        [x for p in parts for x in p.supply],
        [x for p in parts for x in p.demand],
    )


def prices(
    curves: pd.DataFrame, delta_mw: pd.Series | None = None, complex_bids: str = "matched"
) -> pd.DataFrame:
    """Clearing price of each period, with the demand optionally shifted.

    `curves` is the output of `parse_curves` (or of `load`). `delta_mw` is a series indexed by
    timestamp_utc: positive = extra demand (battery charging, in grid MW), negative = extra supply
    (discharging). `complex_bids` chooses how complex bids enter: "matched" (default, their matched volume),
    "offered" or "excluded" (see assumptions).

    Returns timestamp_utc and price_eur_mwh.
    """
    prep = prepare(curves, complex_bids)
    ts = prep.periods["timestamp_utc"]
    delta = None if delta_mw is None else ts.map(delta_mw.to_dict()).fillna(0.0).to_numpy(float)
    return pd.DataFrame({"timestamp_utc": ts, "price_eur_mwh": prep.prices(delta)})
