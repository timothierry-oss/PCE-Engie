"""Daily gas (MIBGAS) and CO2 (ESIOS) prices for the model variables.

    uv run python scripts/09_download_fuels.py      # dates in config/base.yaml, section fuels

Gas: MIBGAS-ES index (pce68.data.mibgas), one Excel file per year stored in data/raw/mibgas/ (the current
year's is always downloaded again). CO2: ESIOS indicator of the config (1391, "Precio de derechos de emision
de despacho de los TNP"), one value per month, repeated on every day of the month. Output:
data/processed/fuels.parquet, one row per local day (day, gas_mibgas_es in €/MWh, co2_eur_t in €/t).
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import pandas as pd
import requests
import yaml

from pce68.data import esios, mibgas

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "mibgas"


def gas(start: date, end: date) -> pd.DataFrame:
    RAW.mkdir(parents=True, exist_ok=True)
    parts = []
    with requests.Session() as s:
        for year in range(start.year, end.year + 1):
            path = RAW / f"MIBGAS_Data_{year}.xlsx"
            if not path.exists() or year >= date.today().year:
                r = s.get(mibgas.URL.format(year=year), timeout=120)
                r.raise_for_status()
                path.write_bytes(r.content)
            g = mibgas.read_indices(path.read_bytes())
            print(f"MIBGAS {year}: {len(g)} days, {g['day'].min()} to {g['day'].max()}")
            parts.append(g)
    g = pd.concat(parts, ignore_index=True)
    return g[(g["day"] >= start) & (g["day"] <= end)]


def co2(ident: int, start: date, end: date) -> pd.DataFrame:
    name, series = esios.indicator(esios.session(), ident, start, end)
    v = series.dropna()
    print(f"ESIOS {ident}: {name} | {len(v)} values")
    monthly = v.groupby(v.index.tz_convert(esios.TZ).strftime("%Y-%m")).first()
    days = pd.date_range(start, end, freq="D")
    out = pd.DataFrame({"day": days.date, "co2_eur_t": days.strftime("%Y-%m").map(monthly)})
    # the current month may not be published yet: the last known value is repeated
    out["co2_eur_t"] = out["co2_eur_t"].ffill()
    return out


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "base.yaml").read_text(encoding="utf-8"))
    fu = cfg["fuels"]
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=date.fromisoformat, default=date.fromisoformat(str(fu["start"])))
    p.add_argument("--end", type=date.fromisoformat,
                   default=date.fromisoformat(str(fu["end"])) if fu.get("end") else date.today())
    args = p.parse_args()

    df = co2(int(fu["co2_esios"]), args.start, args.end).merge(gas(args.start, args.end), on="day",
                                                                 how="left")
    out = ROOT / cfg["data"]["processed_dir"] / "fuels.parquet"
    df[["day", "gas_mibgas_es", "co2_eur_t"]].to_parquet(out, index=False)
    print(f"\n{len(df)} days -> {out.relative_to(ROOT)}; without gas: {df['gas_mibgas_es'].isna().sum()}, "
          f"without CO2: {df['co2_eur_t'].isna().sum()}")
    print(df.assign(month=pd.to_datetime(df["day"]).dt.strftime("%Y-%m")).groupby("month")
          [["gas_mibgas_es", "co2_eur_t"]].mean().round(2).to_string())


if __name__ == "__main__":
    main()
