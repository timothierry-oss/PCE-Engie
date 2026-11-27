from datetime import date

import numpy as np
import pandas as pd
import pytest

from pce68.model.impact import (
    GBMDelta,
    GBMImpact,
    RidgeDelta,
    RidgeImpact,
    adjust_forecast,
    error_metrics,
    monthly_cv,
    parse_periods,
    period_mask,
    periods_suffix,
    predicted_price,
    variables,
    z_columns,
)

FUND = ["demand", "wind", "solar_pv"]


def base(days: int = 4, start: str = "2026-03-02") -> pd.DataFrame:
    """Synthetic quarter-hours: p0 with a trough at midday, solar at midday."""
    first = pd.Timestamp(start, tz="Europe/Madrid")
    ts = pd.date_range(first, periods=96 * days, freq="15min").tz_convert("UTC")
    hour = ts.tz_convert("Europe/Madrid").hour + ts.tz_convert("Europe/Madrid").minute / 60
    solar = np.clip(np.sin((hour - 7) / 12 * np.pi), 0, None) * 15000
    return pd.DataFrame({
        "timestamp_utc": ts, "p0": 100 - solar / 200, "demand": 28000.0, "wind": 6000.0,
        "solar_pv": solar, "gas_mibgas_es": 40.0, "co2_eur_t": 75.0,
    })


def table(days_per_month: int = 3) -> pd.DataFrame:
    """Table like learning_table's: three months, three powers, y = 1 + 0.02 X solar / 15 GW."""
    parts = []
    for month in ("2026-01-05", "2026-02-02", "2026-03-02"):
        z = variables(base(days_per_month, month), FUND)
        for g in (1.0, 5.0, 17.0):
            y = 1 + 0.02 * g * z["solar_pv"].to_numpy() / 15000
            parts.append(z.assign(gw=g, y=y, base_price=z["p0"], fleet_price=y * z["p0"],
                                  day=z["timestamp_utc"].dt.tz_convert("Europe/Madrid").dt.date,
                                  month=month[:7]))
    return pd.concat(parts, ignore_index=True)


def test_variables_day_shape_and_neighbours():
    z = variables(base(2), FUND)
    assert len(z) == 192 and z["hour"].between(0, 23).all()
    assert z["qh"].max() == 95
    # the price one hour before is the one 4 quarters before (and its own in the first quarter)
    np.testing.assert_allclose(z["p0_hour_before"].to_numpy()[4:], z["p0"].to_numpy()[:-4])
    assert z["p0_hour_before"].iloc[0] == z["p0"].iloc[0]
    assert (z["p0_day_range"] == z["p0_day_max"] - z["p0_day_min"]).all()
    np.testing.assert_allclose(z["renewable_share"], (z["wind"] + z["solar_pv"]) / z["demand"])


def test_ridge_without_batteries_gives_one_and_learns_the_effect():
    t = table()
    cols = z_columns(t)
    m = RidgeImpact(cols, alpha=1e-3).fit(t, t["gw"].to_numpy(), t["y"].to_numpy())
    np.testing.assert_allclose(m.predict(t, 0.0), 1.0)
    pred = m.predict(t, t["gw"].to_numpy())
    assert np.abs(pred - t["y"].to_numpy()).max() < 0.05


def test_ignores_undefined_y():
    t = table()
    t.loc[::7, "y"] = np.nan
    cols = z_columns(t)
    for m in (RidgeImpact(cols), GBMImpact(cols, max_iter=20)):
        pred = m.fit(t, t["gw"].to_numpy(), t["y"].to_numpy()).predict(t, t["gw"].to_numpy())
        assert np.isfinite(pred).all()


def test_monthly_cv_does_not_use_the_test_month():
    t = table()
    seen = []

    class Spy(RidgeImpact):
        def fit(self, Z, x, y):
            seen.append(set(Z["month"]))
            return super().fit(Z, x, y)

    preds = monthly_cv(t, {"spy": lambda: Spy(z_columns(t))})
    assert len(seen) == 3 and all(len(v) == 2 for v in seen)
    assert preds["y_spy"].notna().all()
    met = error_metrics(t, preds.assign(y_no_impact=1.0), ["spy", "no_impact"])
    assert set(met["model"]) == {"spy", "no_impact"}


def test_adjust_forecast_multiplies_and_respects_an_unsorted_trajectory():
    t = table()
    m = RidgeImpact(z_columns(t), alpha=1e-3).fit(t, t["gw"].to_numpy(), t["y"].to_numpy())
    fc = base(2, "2027-03-01").rename(columns={"p0": "p_engie"})
    gw = np.where(np.arange(len(fc)) < 96, 0.0, 17.0)  # 0 GW on the first day, 17 GW on the second
    order = np.random.default_rng(0).permutation(len(fc))
    r = adjust_forecast(m, fc.iloc[order], gw[order], FUND)
    assert r["timestamp_utc"].is_monotonic_increasing
    np.testing.assert_allclose(r["gw"].to_numpy(), gw)
    np.testing.assert_allclose(r["y_hat"].to_numpy()[:96], 1.0)
    np.testing.assert_allclose(r["p_adjusted"], r["y_hat"] * r["p_engie"])
    assert r["y_hat"].to_numpy()[96:].max() == pytest.approx(1 + 0.02 * 17, abs=0.05)


def test_p0_squared_weighting_is_the_price_error():
    """Ridge with p0^2 weights on y == ridge on (p^X - p0) with the design multiplied by p0."""
    from sklearn.linear_model import Ridge

    from pce68.model.impact import weights

    t = table()
    rng = np.random.default_rng(1)
    t["y"] = t["y"] + rng.normal(0, 0.05, len(t))
    t["fleet_price"] = t["y"] * t["p0"]
    m = RidgeImpact(z_columns(t), alpha=3.0, weighting="p0_squared")
    m.fit(t, t["gw"].to_numpy(), t["y"].to_numpy())
    p0 = t["p0"].to_numpy()
    s = np.sqrt(p0**2 / np.mean(p0**2))  # square root of the normalised weights
    D = m._design(m._phi(t, fit=False), t["gw"].to_numpy())
    direct = Ridge(alpha=3.0, fit_intercept=False).fit(D * s[:, None], (t["y"].to_numpy() - 1) * s)
    np.testing.assert_allclose(m.ridge_.coef_, direct.coef_, rtol=1e-6, atol=1e-8)
    # the weight of a quarter-hour with p0 = 0.01 is negligible next to one with p0 = 100
    w = weights(np.array([0.01, 100.0]), "p0_squared")
    assert w[0] / w[1] == pytest.approx(1e-8)
    assert weights(p0, "none") is None
    with pytest.raises(ValueError):
        weights(p0, "other")


def test_gbm_accepts_the_weighting():
    t = table()
    cols = z_columns(t)
    m = GBMImpact(cols, weighting="p0_squared", max_iter=20).fit(t, t["gw"].to_numpy(), t["y"].to_numpy())
    assert np.isfinite(m.predict(t, t["gw"].to_numpy())).all()


def test_delta_models_learn_the_additive_effect_even_with_zero_p0():
    t = table()
    t.loc[::5, "p0"] = 0.0  # with p0 = 0 the ratio does not exist, but delta does
    t["fleet_price"] = t["p0"] + 0.02 * t["gw"] * t["solar_pv"] / 15000 * 50
    t["y"] = t["fleet_price"] / t["p0"].replace(0, np.nan)
    cols = z_columns(t)
    x = t["gw"].to_numpy()
    for m in (RidgeDelta(cols, alpha=1e-3), GBMDelta(cols, max_iter=50)):
        m.fit(t, x, t["y"].to_numpy())
        p = predicted_price(m, t, x)
        assert np.isfinite(p).all()
        assert np.abs(p - t["fleet_price"].to_numpy()).mean() < 2.0
    # ridge delta: without batteries, delta = 0 by construction
    np.testing.assert_allclose(RidgeDelta(cols).fit(t, x).predict(t, 0.0), 0.0)


def test_validation_and_forecast_with_a_delta_model():
    t = table()
    cols = z_columns(t)
    preds = monthly_cv(t, {"gbm_delta": lambda: GBMDelta(cols, max_iter=20)})
    np.testing.assert_allclose(preds["p_gbm_delta"] / t["p0"], preds["y_gbm_delta"])
    met = error_metrics(t, preds.assign(y_no_impact=1.0), ["gbm_delta", "no_impact"])
    assert set(met["model"]) == {"gbm_delta", "no_impact"}
    m = RidgeDelta(cols, alpha=1e-3).fit(t, t["gw"].to_numpy())
    fc = base(2, "2027-03-01").rename(columns={"p0": "p_engie"})
    r = adjust_forecast(m, fc, 17.0, FUND)
    assert (r["p_adjusted"] - r["p_engie"]).abs().max() > 0  # there is an effect with 17 GW


def test_parse_periods_and_suffix():
    periods = parse_periods(["2025-10-01:2025-12-31", "2026-01-01:2026-11-12"])
    assert periods == [{"start": date(2025, 10, 1), "end": date(2025, 12, 31)},
                       {"start": date(2026, 1, 1), "end": date(2026, 11, 12)}]
    assert periods_suffix(periods) == "20251001_20261112"
    # same suffix as with the config dates (yaml reads them as date)
    assert periods_suffix([{"start": date(2026, 1, 1), "end": date(2026, 11, 12)}]) == "20260101_20261112"


def test_period_mask_includes_both_ends():
    days = pd.date_range("2026-04-28", "2026-05-03").date
    (a,) = parse_periods(["2026-04-29:2026-05-01"])
    assert period_mask(days, a).tolist() == [False, True, True, True, False, False]
    # works with timestamps too, and with the config's date objects
    assert period_mask(pd.Series(pd.to_datetime(days)), {"start": date(2026, 5, 3), "end": date(2026, 5, 3)}
                       ).tolist() == [False] * 5 + [True]


@pytest.mark.parametrize("text", ["2026-01-01", "2026-01-01:2026-02-01:2026-03-01", "2026-03-01:2026-01-01"])
def test_parse_periods_rejects_wrong_formats(text):
    with pytest.raises(ValueError):
        parse_periods([text])
