"""Formatted tables for the Excel files of reports/ and data/processed/ (used by several scripts)."""

from __future__ import annotations

import numpy as np
import openpyxl.styles
import openpyxl.utils
import pandas as pd

BLUE = "1F3864"
F_TITLE = openpyxl.styles.Font(name="Arial", size=14, bold=True, color=BLUE)
F_HDR = openpyxl.styles.Font(name="Arial", size=10, bold=True)
F_TXT = openpyxl.styles.Font(name="Arial", size=10)
F_NOTE = openpyxl.styles.Font(name="Arial", size=9, italic=True, color="666666")
FILL_HDR = openpyxl.styles.PatternFill("solid", fgColor="DCE6F1")


def cell(v):
    """Converts a pandas/numpy value into something openpyxl writes properly.

    NaN must come out as an empty cell: openpyxl writes them literally and Excel then opens the file as
    damaged. In object columns they arrive as Python floats, not numpy ones, so any scalar is checked.
    """
    if v is None or (np.isscalar(v) and pd.isna(v)) or v is pd.NaT:
        return None
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.floating):
        return float(v)
    if isinstance(v, pd.Timestamp):
        return v.tz_localize(None) if v.tzinfo else v
    return v


def table(ws, row0, df: pd.DataFrame, formats: dict[str, str] | None = None) -> int:
    """Writes a DataFrame as a table with a header row. Returns the last row."""
    for j, col in enumerate(df.columns, start=1):
        c = ws.cell(row=row0, column=j, value=str(col))
        c.font, c.fill = F_HDR, FILL_HDR
        c.alignment = openpyxl.styles.Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[openpyxl.utils.get_column_letter(j)].width = max(12, min(26, len(str(col)) + 4))

    for i, (_, r) in enumerate(df.iterrows(), start=row0 + 1):
        for j, col in enumerate(df.columns, start=1):
            c = ws.cell(row=i, column=j, value=cell(r[col]))
            c.font = F_TXT
            if formats and col in formats:
                c.number_format = formats[col]
    return row0 + len(df)
