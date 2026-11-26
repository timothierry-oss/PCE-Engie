"""Gas price in Spain: daily MIBGAS-ES index of the organised gas market (MIBGAS).

    uv run python scripts/09_download_fuels.py

MIBGAS publishes one freely accessible Excel file per year (MIBGAS_Data_YYYY.xlsx, about 3 MB). The sheet
"MIBGAS Indexes" has one row per delivery day ("Delivery day") and several indices in €/MWh.

Assumptions (open to review):

* The "MIBGAS-ES Index" column is used: reference index for gas delivered at the PVB (Spanish grid) on
  that day. The last day of the file has no index yet (NaN).
* The gas delivery day (6 am to 6 am) is assigned as a whole to the local day of the power market.
"""

from __future__ import annotations

import io

import pandas as pd

URL = "https://www.mibgas.es/en/file-access/MIBGAS_Data_{year}.xlsx?path=AGNO_{year}/XLS"
SHEET = "MIBGAS Indexes"
COLUMN = "MIBGAS-ES Index"


def read_indices(content: bytes) -> pd.DataFrame:
    """Yearly MIBGAS Excel -> columns day (date) and gas_mibgas_es (€/MWh), without empty days."""
    df = pd.read_excel(io.BytesIO(content), sheet_name=SHEET)
    col = [c for c in df.columns if str(c).replace("\n", " ").startswith(COLUMN)]
    if not col:
        raise ValueError(f"sheet {SHEET!r} has no column {COLUMN!r}: {list(df.columns)}")
    out = pd.DataFrame({
        "day": pd.to_datetime(df.iloc[:, 0], errors="coerce").dt.date,
        "gas_mibgas_es": pd.to_numeric(df[col[0]], errors="coerce"),
    }).dropna()
    return out.drop_duplicates("day").sort_values("day", ignore_index=True)
