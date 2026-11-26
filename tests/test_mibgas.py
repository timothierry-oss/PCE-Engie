import io
from datetime import date, datetime

import pytest
from openpyxl import Workbook

from pce68.data.mibgas import read_indices


def excel(header: list, rows: list) -> bytes:
    wb = Workbook()
    wb.active.title = "Disclaimer"
    ws = wb.create_sheet("MIBGAS Indexes")
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


HEADER = ["Delivery day", "MIBGAS PVB Last Price Index Day-Ahead\n[EUR/MWh]", "MIBGAS-ES Index\n[EUR/MWh]"]


def test_reads_the_es_index_sorted_and_without_empty_days():
    content = excel(HEADER, [
        [datetime(2026, 11, 12), 86.4, None],  # last day: no index yet
        [datetime(2026, 11, 11), 85.3, 84.24],
        [datetime(2026, 11, 10), 82.0, 84.15],
    ])
    g = read_indices(content)
    assert list(g["day"]) == [date(2026, 11, 10), date(2026, 11, 11)]
    assert list(g["gas_mibgas_es"]) == [84.15, 84.24]


def test_without_the_column_fails_with_a_clear_message():
    with pytest.raises(ValueError, match="MIBGAS-ES Index"):
        read_indices(excel(HEADER[:2], [[datetime(2026, 11, 11), 85.3]]))
