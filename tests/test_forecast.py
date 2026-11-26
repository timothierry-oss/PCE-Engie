import numpy as np
import pandas as pd

from pce68.model.forecast import (
    FILE_COLUMNS,
    REAL_VARIABLES,
    coverage,
    read_forecast,
    to_hours,
    to_quarter_hours,
)


def forecast_file(tmp_path, n=6, start="2027-03-28 00:00"):
    """Synthetic Excel with the March clock change (on 28/03/2027 at 02:00 it jumps to 03:00)."""
    jump = pd.Timestamp("2027-03-28 02:00")
    hours = [h for h in pd.date_range(start, periods=n + 1, freq="h") if h != jump][:n]
    df = pd.DataFrame({c: np.ones(n) for c in FILE_COLUMNS})
    df["FechaLocal"] = hours
    df["PRECIO_ES"] = np.arange(n) * 10.0
    df["DEMANDA_ES"], df["IMPORT_ES"] = -30000.0, 2000.0
    df["EXPORT_ES"] = pd.Series([-3000.0] * n, dtype=object)
    df.loc[1, "EXPORT_ES"] = "-4011,2vsc"
    path = tmp_path / "f.xlsx"
    df.to_excel(path, index=False)
    return path


def test_read_repairs_the_text_and_warns(tmp_path):
    df, warnings = read_forecast(forecast_file(tmp_path))
    assert df.loc[1, "EXPORT_ES"] == -4011.2 and df["EXPORT_ES"].dtype.kind == "f"
    assert len(warnings) == 1 and "EXPORT_ES" in warnings[0]


def test_to_quarter_hours_signs_hours_and_clock_change(tmp_path):
    df, _ = read_forecast(forecast_file(tmp_path))
    q = to_quarter_hours(df, gas=40.0, co2=75.0, pumped_consumption=-300.0)
    assert len(q) == 4 * len(df) and q["timestamp_utc"].is_monotonic_increasing
    assert q["timestamp_utc"].is_unique
    assert (q["demand"] == 30000.0).all()                               # sign changed
    assert q.loc[0, "net_imports"] == 2000.0 - 3000.0                   # balance = IMPORT + EXPORT (negative)
    assert (q["gas_mibgas_es"] == 40.0).all() and (q["pumped_consumption"] == -300.0).all()
    # the quarter-hour after 01:00 local (00:00 UTC) is 03:00 local: 2 local hours = 1 UTC hour
    step = q["timestamp_utc"].diff().dropna()
    assert step.max() == pd.Timedelta(minutes=15)                       # continuous UTC, no gaps
    mean = to_hours(q.assign(x=q["p_engie"]), ["x"])
    assert len(mean) == len(df) and np.allclose(mean["x"], df["PRECIO_ES"])


def test_coverage_counts_hours_out_of_range():
    ts = pd.date_range("2027-01-01", periods=4, freq="h", tz="UTC")
    ref = pd.DataFrame({c: [0.0, 10.0] for c in REAL_VARIABLES})
    fc = pd.DataFrame({c: [5.0, 5.0, 5.0, 5.0] for c in REAL_VARIABLES}).assign(timestamp_utc=ts)
    fc.loc[0, "solar_pv"] = 99.0
    t = coverage(fc, ref)
    assert t.loc[2027, "solar_pv"] == 25.0 and t.loc[2027, "all_in_range_pct"] == 75.0
    fc.loc[1, "combined_cycle"] = 99.0  # out of range only on combined cycles
    t = coverage(fc, ref)
    assert t.loc[2027, "all_in_range_pct"] == 50.0 and t.loc[2027, "all_in_range_excl_ccgt_pct"] == 75.0


def test_select_case_defaults_to_the_first_and_refuses_unknown_names():
    import pytest

    from pce68.model.forecast import select_case

    cfg = {"cases": [{"name": "base_case", "file": "a.xlsx"}, {"name": "high_gas", "file": "b.xlsx"}]}
    assert select_case(cfg)["file"] == "a.xlsx"
    assert select_case(cfg, "high_gas")["file"] == "b.xlsx"
    with pytest.raises(ValueError, match="unknown forecast case"):
        select_case(cfg, "other")
    with pytest.raises(ValueError, match="empty"):
        select_case({"cases": []})
