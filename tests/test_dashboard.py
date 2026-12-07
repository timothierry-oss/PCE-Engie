"""Data layer of the results app (pce68.dashboard), on small made-up tables: no project data needed."""

import json

import numpy as np
import pandas as pd
import pytest

from pce68 import dashboard as db
from pce68.economics import max_supportable_cost, pv_cost
from pce68.uncertainty import REVENUE

SCENARIO = {"embedded_storage": "none", "damping": 1.0, "duration_h": 2.0, "horizon": "month"}


def summary(revenue: dict, embedded_gw: float = 0.0, price_taker: float = 100.0, **factors) -> pd.DataFrame:
    """Annual summary of one variant: revenue = {(year, gw): k€/MW/year}."""
    f = {**SCENARIO, **factors}
    rows = [{"year": y, "fleet": g, "gw": float(g), REVENUE: v, "embedded_gw": embedded_gw,
             "revenue_price_taker_keur_mw_year": price_taker, **f, "name": db.scenario_name(f)}
            for (y, g), v in revenue.items()]
    return pd.DataFrame(rows)


def test_labels_and_level_order():
    assert db.scenario_name(SCENARIO) == "b-none_a1_2h_month"
    assert db.scenario_label(SCENARIO) == "B none · α 100% · 2 h · month"
    assert db.level_label("damping", 0.75) == "75 %" and db.level_label("duration_h", 4) == "4 h"
    df = pd.concat([summary({(2027, 1): 1.0}, embedded_storage=b, horizon=h, damping=a)
                    for b in ("estimated", "none") for h in ("day", "month") for a in (0.5, 1.0)])
    lv = db.levels(df)
    assert lv["embedded_storage"] == ["none", "estimated"] and lv["horizon"] == ["month", "day"]
    assert lv["damping"] == [1.0, 0.5]
    status = db.readable_status("depends on mainly embedded_storage: x")
    assert status.startswith("Depends mainly on Batteries")


def test_revenue_curves_average_and_marginal():
    rows = summary({(2030, 1): 40.0, (2030, 2): 30.0, (2030, 4): 15.0})
    c = db.revenue_curves(rows)
    assert c["average"].tolist() == [40.0, 30.0, 15.0]
    # T(X) = R X: 40, 60, 60 -> marginal 40, 20, 0
    assert np.allclose(c["marginal"], [40.0, 20.0, 0.0])
    # with B = 1 GW already in the forecast: X <= B dropped, the first segment starts at B (price taker)
    c = db.revenue_curves(summary({(2030, 1): np.nan, (2030, 2): 30.0}, embedded_gw=1.0, price_taker=50.0))
    assert c["gw"].tolist() == [2.0] and np.isclose(c["marginal"].iloc[0], (60 - 50) / 1)


def test_supportable_cost_by_gw_matches_economics():
    rev = {(y, g): 100.0 / g for y in range(2027, 2031) for g in (1, 2)}
    rows = summary(rev)
    sup = db.supportable_by_gw(rows, 2027, 0.07, 10, 0.0)
    expected, n = max_supportable_cost(2027, {y: 100.0 for y in range(2027, 2031)}, 0.07, 10, 0.0)
    assert np.isclose(sup.set_index("gw").loc[1.0, "max_supportable_cost_keur_mw"], expected)
    assert sup["years_covered"].tolist() == [4, 4] and sup["truncated"].all()
    # a year of life not computed -> not computable (NaN), never a shorter life
    rows.loc[(rows["year"] == 2029) & (rows["gw"] == 2), REVENUE] = np.nan
    sup = db.supportable_by_gw(rows, 2027, 0.07, 10, 0.0).set_index("gw")
    assert np.isnan(sup.loc[2.0, "max_supportable_cost_keur_mw"]) and not sup.loc[2.0, "truncated"]
    gw, status = db.break_even_fleet(db.supportable_by_gw(summary(rev), 2027, 0.07, 10, 0.0), expected * 0.75)
    assert status == "crossing" and 1 < gw < 2


def test_supportable_band_over_variants():
    a = summary({(2027, 1): 10.0}, damping=1.0)
    b = summary({(2027, 1): 20.0}, damping=0.5)
    c = summary({(2027, 1): 99.0}, duration_h=4.0)
    band = db.supportable_band(pd.concat([a, b, c]), 2.0, 2027, 0.0, 1, 0.0)
    assert band.iloc[0][["min", "max", "variants"]].tolist() == [10.0, 20.0, 2]


def test_build_now_or_wait_discounts_and_npv():
    rows = summary({(y, 5): 50.0 for y in range(2027, 2041)})
    w = db.build_now_or_wait(rows, 5.0, [2027, 2030], 0.05, 10, 0.0, 2027, 300.0, 10.0)
    w = w.set_index("install_year")
    sup = w.loc[2030, "max_supportable_cost_keur_mw"]
    assert np.isclose(w.loc[2030, "max_supportable_cost_ref_keur_mw"], sup / 1.05**3)
    # NPV = present value of the revenues - capex - present value of the fixed O&M (full life, no degradation)
    assert np.isclose(w.loc[2027, "npv_ref_keur_mw"], sup - pv_cost(300.0, 10.0, 0.05, 10))
    assert "npv_ref_keur_mw" not in db.build_now_or_wait(rows, 5.0, [2027], 0.05, 10, 0.0, 2027)


def hourly_table() -> pd.DataFrame:
    """Two local days of made-up hourly prices, with and without a 5 GW fleet."""
    t = pd.date_range("2027-06-01", periods=48, freq="h", tz="Europe/Madrid").tz_convert("UTC")
    hour = np.arange(48) % 24
    base = np.where((hour >= 11) & (hour <= 16), 10.0, 80.0)
    net = np.where((hour >= 11) & (hour <= 16), 1000.0, np.where(hour >= 20, -1500.0, 0.0))
    return pd.DataFrame({"timestamp_utc": t, "p_engie": base, "lp_5GW": base + net / 200,
                         "net_charge_mw_5": net, "installed_mw_5": 5000.0})


def test_hourly_profiles(tmp_path):
    path = tmp_path / "forecast_lp.parquet"
    hourly_table().to_parquet(path)
    h = db.load_hourly(path)
    assert db.fleets_in(h) == [5.0] and h["hour"].iloc[0] == 0 and h["season"].iloc[0] == "JJA"
    p = db.mean_profile(h, 5.0)
    assert len(p) == 24 and p.loc[p["hour"] == 12, "with"].item() == 15.0
    assert p.loc[p["hour"] == 21, "net_mw"].item() == -1500.0
    d = db.day_profile(h, h["date"].iloc[0], 5.0)
    assert len(d) == 24 and d["local_time"].dt.tz is None
    assert db.daily_spread(d["without"]) == 70.0
    assert db.daily_spread(d["with"]) < 70.0
    assert np.isnan(db.daily_spread(pd.Series([1.0, 2.0, 3.0])))


def test_load_variants_reads_the_runs_then_the_summary(tmp_path):
    cfg = {"uncertainty": {"runs": "runs", "output": "out"}}
    with pytest.raises(FileNotFoundError, match="no results found"):
        db.load_variants(tmp_path, cfg)
    rows = summary({(2027, 1): 5.0}).drop(columns=["gw", "name", *db.FACTORS])
    folder = tmp_path / "runs" / db.scenario_name(SCENARIO)
    folder.mkdir(parents=True)
    rows.to_csv(folder / "annual_summary.csv", index=False)
    (folder / "done.json").write_text(json.dumps({"factors": SCENARIO, "years": None, "finished": "x",
                                                  "commit": "abc", "seconds": 1}))
    pd.DataFrame({"year": [2027], "all_in_range_excl_ccgt_pct": [40.0]}).to_csv(folder / "coverage.csv")
    df, source = db.load_variants(tmp_path, cfg)
    assert source == "runs" and df["name"].tolist() == ["b-none_a1_2h_month"]
    assert db.run_info(tmp_path, cfg)["commit"].tolist() == ["abc"]
    assert db.extrapolation_years(db.coverage(tmp_path, cfg), 50) == [2027]
