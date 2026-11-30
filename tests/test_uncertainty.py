import json

import numpy as np
import pandas as pd
import pytest

from pce68.uncertainty import (
    command,
    crossover_gw,
    is_done,
    load_runs,
    marginal_negative_gw,
    responsible_factor,
    runs_folder,
    tornado,
    variant_name,
    variants,
    window_mean,
)

FACTORS = {"embedded_storage": ["none", "estimated"], "damping": [1.0, 0.75, 0.5], "duration_h": [2, 4],
           "horizon": ["month", "day"]}
CENTRAL = {"embedded_storage": "none", "damping": 1.0, "horizon": "month"}


def test_variant_names_are_readable_and_unique():
    assert variant_name("estimated", 0.75, 4, "day") == "b-estimated_a0.75_4h_day"
    assert variant_name("none", 1.0, 2.0, "month") == "b-none_a1_2h_month"
    grid = variants(FACTORS)
    assert len(grid) == 24 and len({v["name"] for v in grid}) == 24
    assert grid[0]["name"] == "b-none_a1_2h_month"
    with pytest.raises(ValueError, match="lacks"):
        variants({"damping": [1.0]})


def test_command_and_test_folder(tmp_path):
    v = variants(FACTORS)[-1]
    args = command(tmp_path / "14.py", v, tmp_path / "out", [2027])
    assert args[args.index("--embedded-storage") + 1] == "estimated"
    assert args[args.index("--damping") + 1] == "0.5" and args[-2:] == ["--years", "2027"]
    assert runs_folder(tmp_path / "uncertainty", None).name == "uncertainty"
    assert runs_folder(tmp_path / "uncertainty", [2030, 2027]).name == "uncertainty_y2027-2030"


def write_run(folder, v, years, rows):
    folder.mkdir(parents=True)
    pd.DataFrame(rows).to_csv(folder / "annual_summary.csv", index=False)
    factors = {k: v[k] for k in v if k != "name"}
    (folder / "done.json").write_text(json.dumps({"factors": factors, "years": years}))


def test_a_finished_variant_is_skipped_only_for_the_same_years(tmp_path):
    v = variants(FACTORS)[0]
    folder = tmp_path / v["name"]
    assert not is_done(folder)
    write_run(folder, v, [2027], [{"year": 2027, "fleet": 1, "revenue_equilibrium_keur_mw_year": 50.0}])
    assert is_done(folder, [2027]) and not is_done(folder, None)
    (tmp_path / "unfinished").mkdir()  # no done.json: ignored
    df = load_runs(tmp_path)
    assert len(df) == 1 and df.loc[0, "embedded_storage"] == "none" and df.loc[0, "gw"] == 1.0


def panel():
    """Two years, two GW, every variant; revenue = 100 - 5 GW, lowered by the factors."""
    rows = []
    for v in variants(FACTORS):
        for year in (2027, 2028):
            for gw in (5.0, 10.0):
                r = 100 - 5 * gw - 20 * (v["embedded_storage"] == "estimated") - 10 * (1 - v["damping"]) \
                    - 4 * (v["horizon"] == "day")
                rows.append({**v, "year": year, "gw": gw, "revenue_equilibrium_keur_mw_year": r})
    return pd.DataFrame(rows)


def test_window_mean_needs_every_year():
    df = panel()
    w = window_mean(df, (2027, 2028))
    assert (w["revenue_equilibrium_keur_mw_year"].notna()).all()
    df.loc[(df["year"] == 2028) & (df["gw"] == 10.0), "revenue_equilibrium_keur_mw_year"] = np.nan
    w = window_mean(df, (2027, 2028))
    assert w.loc[w["gw"] == 10.0, "revenue_equilibrium_keur_mw_year"].isna().all()
    assert w.loc[w["gw"] == 5.0, "revenue_equilibrium_keur_mw_year"].notna().all()


def test_tornado_moves_one_factor_at_a_time_and_sorts_by_width():
    centre, t = tornado(panel(), CENTRAL, 10.0, 2027, 2.0, FACTORS)
    assert centre == 50.0
    assert t["factor"].tolist() == ["embedded_storage", "damping", "horizon"]   # widths 20, 5, 4
    row = t.iloc[1]
    assert row["low"] == 45.0 and row["high"] == 50.0 and row["levels"][0.5] == 45.0


def test_crossover_and_marginal_negative():
    assert crossover_gw([1, 5, 17], [10.0, 2.0, -10.0]) == pytest.approx(7.0)
    assert np.isnan(crossover_gw([1, 5], [3.0, 1.0])) and np.isnan(crossover_gw([1, 5], [-1.0, -3.0]))
    # R = 100 - 5 X: marginal 100 - 10 x midpoint, zero at 10 GW
    gw = np.array([1, 2, 3, 5, 7.5, 10, 12.5, 15, 17])
    assert marginal_negative_gw(gw, 100 - 5 * gw) == pytest.approx(10.0)
    assert np.isnan(marginal_negative_gw(gw, np.full(len(gw), 50.0)))


def test_responsible_factor():
    t = pd.DataFrame({"embedded_storage": ["none", "none", "estimated", "estimated"],
                      "horizon": ["month", "day", "month", "day"], "holds": [True, True, False, False]})
    assert responsible_factor(t) == "embedded_storage"
    t["holds"] = [True, True, True, False]
    assert responsible_factor(t).startswith("mainly")


def claims_panel():
    """2 h: R = 100 - 5 X, 4 h: R = 120 - 7 X (4 h better below 10 GW), minus 2 per year after 2027.
    With B estimated (2 GW), the 1 GW fleet is already in the forecast (NaN)."""
    rows = []
    for v in variants(FACTORS):
        for year in range(2027, 2034):
            for gw in (1.0, 5.0, 10.0, 17.0):
                r = (100 - 5 * gw) if v["duration_h"] == 2 else (120 - 7 * gw)
                r -= 2 * (year - 2027)
                est = v["embedded_storage"] == "estimated"
                pt = (100 if v["duration_h"] == 2 else 120) - 2 * (year - 2027)
                rows.append({**v, "year": year, "gw": gw, "embedded_gw": 2.0 if est else 0.0,
                             "revenue_price_taker_keur_mw_year": pt - (10 if est and v["duration_h"] == 2
                                                                       else 14 if est else 0),
                             "revenue_equilibrium_keur_mw_year": np.nan if est and gw <= 2 else r})
    return pd.DataFrame(rows)


def test_claims_robust_or_depending_on_a_factor():
    from pce68.uncertainty import evaluate_claims

    claims = {"drop_pct": 50, "drop_from_gw": 1, "drop_to_gw": 17, "duration_small_gw": [1, 5],
              "duration_large_gw": 17, "marginal_year": 2030, "install_years": [2027, 2030],
              "install_span": 4, "install_gw": [5, 17]}
    per, summary = evaluate_claims(claims_panel(), claims, (2027, 2030))
    s = summary.set_index("claim")
    # 1 GW is not computed with B estimated: not evaluable there, so it depends on that factor
    assert s.loc["1", "true"] == 12 and s.loc["1", "evaluable"] == 12
    unevaluable = "depends on embedded_storage: true in every evaluable variant, not evaluable in {}"
    assert s.loc["1", "status"] == unevaluable.format(12)
    assert s.loc["1b", "status"] == "robust" and s.loc["1b", "variants"] == 24
    assert s.loc["2", "variants"] == 12 and s.loc["2", "status"] == unevaluable.format(6)
    assert s.loc["2", "value_min"] == pytest.approx(10.0) and s.loc["2", "value_max"] == pytest.approx(10.0)
    # marginal revenue 94 - 5 (X1 + X2): crosses 0 between the 5-10 and 10-17 GW segments
    assert s.loc["3", "status"] == "robust" and 7.5 < s.loc["3", "value_min"] < 12
    assert s.loc["4 (5 GW)", "status"] == "robust" and s.loc["4 (5 GW)", "value_min"] == pytest.approx(24.0)
    assert set(per.columns) >= {"claim", "variant", "evaluable", "holds", "value", "embedded_storage"}


def test_claim_status_when_nothing_or_nothing_true_can_be_evaluated():
    from pce68.uncertainty import claim_status, evaluate_claims

    g = pd.DataFrame({"evaluable": [False, False], "holds": [False, False], "horizon": ["month", "day"]})
    assert claim_status(g) == "not evaluable"
    g["evaluable"] = [True, False]
    assert claim_status(g) == "false in every evaluable variant (not evaluable in 1)"
    # true wherever evaluable, unevaluable elsewhere: not robust, and the status says the factor does not
    # make it false; when it is false somewhere, plain "depends on"
    g = pd.DataFrame({"evaluable": [True, True, False, False], "holds": [True, True, False, False],
                      "horizon": ["month", "day", "month", "day"],
                      "embedded_storage": ["none", "none", "estimated", "estimated"]})
    assert claim_status(g) == ("depends on embedded_storage: true in every evaluable variant, "
                               "not evaluable in 2")
    g["evaluable"] = True
    assert claim_status(g) == "depends on embedded_storage"
    # a missing year: the claim is listed as not evaluable instead of disappearing
    claims = {"drop_pct": 50, "drop_from_gw": 1, "drop_to_gw": 17, "duration_small_gw": [1, 5],
              "duration_large_gw": 17, "marginal_year": 2040, "install_years": [2027, 2030],
              "install_span": 4, "install_gw": [5]}
    _, summary = evaluate_claims(claims_panel(), claims, (2027, 2030))
    assert summary.set_index("claim").loc["3", "status"] == "not evaluable"
