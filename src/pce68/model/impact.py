"""Fast approximation of the batteries' impact simulator (stages 2 and 3 of the client document).

Document: docs/BESS-cannibalization.md. The document's notation:

    p0_{d,t}   historical price of quarter-hour t of day d
    p^X_{d,t}  price simulated with X GW of batteries (scripts/08_simulate_grid.py)
    y_{d,t}(X) = p^X / p0, only where p0 != 0
    y = f(t, X, z) + e          (stage 2: z = observable fundamentals, no day identifier)
    p'_{s,t} = f^(t, X_s, z^E) * p^E_{s,t}     (stage 3: ENGIE forecast adjusted)

Variables z (`variables`): hour and quarter-hour, weekday, weekend, season (sine and cosine of the day of
year), p0 and the prices one hour before and after, shape of the day (mean, minimum, maximum and range of
p0 over the local day), ESIOS fundamentals (list in config/base.yaml, model), renewable share (wind + solar
+ hydro) / demand, MIBGAS-ES gas and CO2.

Models (same interface: fit(Z, x_gw, y) and predict(Z, x_gw)):

* RidgeImpact: y = 1 + x * a(z) + x^2 * b(z), with x = X / 10 GW and a, b linear in phi(z) (hour as
  indicators, p0 as splines, the rest standardised). Without batteries it gives y = 1 by construction and
  each coefficient reads as the effect of a variable per GW: it is the "transparent" model.
* GBMImpact: HistGradientBoostingRegressor on (X, z), more flexible and without an imposed shape in X.

Assumptions (open to review):

* Trained on every p0 != 0, as the document says. With p0 close to 0 the ratios are huge (hundreds or
  thousands); p0 = 0 rows do not enter (y does not exist) and there the predicted price is 0 * y = 0 whatever
  X is.
* Weighting (`weighting`): "none" = least squares on y, dominated by those huge ratios. "p0_squared" =
  weight w = p0^2 on each quarter-hour. Since (y^ p0 - p^X)^2 = p0^2 (y^ - y)^2, it is exactly minimising the
  squared error in PRICE, without changing the document's formula. Weights are normalised to mean 1
  (w / mean(w)), so that alpha_ridge means the same with and without weighting. Limit: with p0 ~ 0 the model
  can only give p^ ~ 0, not the price rise caused by the batteries charging at midday.
* No public holidays: only weekends are distinguished.
* Gas of the day (MIBGAS-ES); monthly CO2 (ESIOS 1391, see config fuels).
* Fundamentals: actual ESIOS values, not forecasts. In stage 3 the z^E of ENGIE's forecast must be given
  with the same columns and units (mean MW of the quarter-hour).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import SplineTransformer

from pce68.features.metrics import daily_spread

TZ = "Europe/Madrid"
GW_SCALE = 10.0
RENEWABLES = ("wind", "solar_pv", "solar_thermal", "hydro")


# ── Training periods


def parse_periods(texts: list[str]) -> list[dict]:
    """["YYYY-MM-DD:YYYY-MM-DD", ...] -> [{start, end}, ...], like model.periods in the config."""
    periods = []
    for text in texts:
        parts = text.split(":")
        if len(parts) != 2:
            raise ValueError(f"period {text!r}: expected YYYY-MM-DD:YYYY-MM-DD")
        start, end = (pd.Timestamp(p).date() for p in parts)
        if end < start:
            raise ValueError(f"period {text!r}: the end is before the start")
        periods.append({"start": start, "end": end})
    return periods


def periods_suffix(periods: list[dict]) -> str:
    """YYYYMMDD_YYYYMMDD: first start and last end (name of the outputs of scripts/10 and 11)."""
    start = min(pd.Timestamp(q["start"]) for q in periods)
    end = max(pd.Timestamp(q["end"]) for q in periods)
    return f"{start:%Y%m%d}_{end:%Y%m%d}"


def period_mask(days, period: dict) -> np.ndarray:
    """True for each local day of `days` that falls in `period` ({start, end}, both days included)."""
    d = pd.to_datetime(pd.Series(days)).dt.date.to_numpy()
    start, end = pd.Timestamp(period["start"]).date(), pd.Timestamp(period["end"]).date()
    return np.asarray((d >= start) & (d <= end), bool)


# ── Variables


def variables(df: pd.DataFrame, fundamentals: list[str]) -> pd.DataFrame:
    """Variables z of each quarter-hour.

    `df`: one row per timestamp_utc (no repeats), with p0 (€/MWh), the `fundamentals` columns, gas_mibgas_es
    and co2_eur_t. Works for history (p0 = base_price) and for a forecast (p0 = p^E). Returns the variables
    in the same row order.
    """
    df = df.sort_values("timestamp_utc").reset_index(drop=True)
    local = df["timestamp_utc"].dt.tz_convert(TZ)
    z = pd.DataFrame({"timestamp_utc": df["timestamp_utc"]})
    z["hour"] = local.dt.hour
    z["qh"] = local.dt.hour * 4 + local.dt.minute // 15
    z["weekday"] = local.dt.dayofweek
    z["weekend"] = (z["weekday"] >= 5).astype(float)
    angle = 2 * np.pi * (local.dt.dayofyear - 1) / 365.25
    z["season_sin"], z["season_cos"] = np.sin(angle), np.cos(angle)

    p0 = df.set_index("timestamp_utc")["p0"]
    z["p0"] = p0.to_numpy(float)
    for name, dt in (("p0_hour_before", -1), ("p0_hour_after", 1)):
        neighbour = p0.reindex(df["timestamp_utc"] + pd.Timedelta(hours=dt)).to_numpy(float)
        z[name] = np.where(np.isnan(neighbour), z["p0"], neighbour)
    day = local.dt.date
    g = z.groupby(day)["p0"]
    z["p0_day_mean"], z["p0_day_min"] = g.transform("mean"), g.transform("min")
    z["p0_day_max"] = g.transform("max")
    z["p0_day_range"] = z["p0_day_max"] - z["p0_day_min"]

    for c in fundamentals:
        z[c] = df[c].to_numpy(float)
    ren = [c for c in RENEWABLES if c in df]
    if ren and "demand" in df:
        z["renewable_share"] = df[ren].sum(axis=1, min_count=1) / df["demand"]
    z["gas"] = df["gas_mibgas_es"].to_numpy(float)
    z["co2"] = df["co2_eur_t"].to_numpy(float)
    return z


def learning_table(panel: pd.DataFrame, fund: pd.DataFrame, fuels: pd.DataFrame,
                   fundamentals: list[str]) -> pd.DataFrame:
    """Grid panel (analysed days only) with the z variables of each quarter-hour."""
    panel = panel[panel["analysed"]]
    base = (panel.drop_duplicates("timestamp_utc")[["timestamp_utc", "base_price"]]
            .rename(columns={"base_price": "p0"}))
    base = base.merge(fund[["timestamp_utc", *fundamentals]], on="timestamp_utc", how="left")
    base["day"] = base["timestamp_utc"].dt.tz_convert(TZ).dt.date
    fuels = fuels.assign(day=pd.to_datetime(fuels["day"]).dt.date)
    base = base.merge(fuels[["day", "gas_mibgas_es", "co2_eur_t"]], on="day", how="left")
    z = variables(base, fundamentals)
    t = panel.merge(z.drop(columns="p0"), on="timestamp_utc", how="left")
    t["p0"] = t["base_price"]
    t["month"] = pd.to_datetime(t["day"]).dt.strftime("%Y-%m")
    return t.reset_index(drop=True)


def z_columns(t: pd.DataFrame) -> list[str]:
    """Columns holding z variables in a table from `learning_table` or `variables`."""
    excluded = {"timestamp_utc", "day", "month", "gw", "base_price", "fleet_price", "fleet_mw",
                "stored_mwh", "analysed", "resolution_min", "y"}
    return [c for c in t.columns if c not in excluded]


# ── Models

WEIGHTINGS = ("none", "p0_squared")


def weights(p0, weighting: str) -> np.ndarray | None:
    """Weight of each quarter-hour in the fit: None (all equal) or p0^2 normalised to mean 1."""
    if weighting == "none":
        return None
    if weighting == "p0_squared":
        w = np.asarray(p0, float) ** 2
        return w / w.mean()
    raise ValueError(f"weighting must be one of {WEIGHTINGS}, not {weighting!r}")


class RidgeImpact:
    """y = 1 + x a(z) + x^2 b(z), with x = GW / 10 and a, b linear in phi(z) (see the module header)."""

    name = "ridge"

    def __init__(self, columns: list[str], alpha: float = 10.0, weighting: str = "none"):
        self.columns, self.alpha, self.weighting = columns, alpha, weighting
        self.continuous = [c for c in columns if c not in ("hour", "qh", "weekday", "p0")]

    def _phi(self, Z: pd.DataFrame, fit: bool) -> np.ndarray:
        num = Z[self.continuous].to_numpy(float)
        p0 = Z[["p0"]].to_numpy(float)
        if fit:
            self.median_ = np.nanmedian(num, axis=0)
            num = np.where(np.isnan(num), self.median_, num)
            self.mean_, self.std_ = num.mean(axis=0), num.std(axis=0) + 1e-9
            self.splines_ = SplineTransformer(n_knots=6, degree=3, knots="quantile",
                                              extrapolation="linear").fit(p0)
        num = np.where(np.isnan(num), self.median_, num)
        num = (num - self.mean_) / self.std_
        hours = np.eye(24)[Z["hour"].to_numpy(int)]
        return np.hstack([hours, self.splines_.transform(p0), num])

    def _design(self, phi: np.ndarray, x_gw) -> np.ndarray:
        x = np.broadcast_to(np.asarray(x_gw, float) / GW_SCALE, (len(phi),))[:, None]
        return np.hstack([phi * x, phi * x**2])

    def fit(self, Z: pd.DataFrame, x_gw, y) -> RidgeImpact:
        y = np.asarray(y, float)
        ok = np.isfinite(y)
        phi = self._phi(Z.loc[ok], fit=True)
        x = np.asarray(x_gw, float)[ok] if np.ndim(x_gw) else x_gw
        w = weights(Z.loc[ok, "p0"], self.weighting)
        self.ridge_ = Ridge(alpha=self.alpha, fit_intercept=False).fit(self._design(phi, x), y[ok] - 1,
                                                                       sample_weight=w)
        return self

    def predict(self, Z: pd.DataFrame, x_gw) -> np.ndarray:
        return 1 + self._design(self._phi(Z, fit=False), x_gw) @ self.ridge_.coef_


class GBMImpact:
    """HistGradientBoostingRegressor on (X, z)."""

    name = "gbm"

    def __init__(self, columns: list[str], weighting: str = "none", **params):
        self.columns, self.weighting, self.params = columns, weighting, params

    def _matrix(self, Z: pd.DataFrame, x_gw) -> np.ndarray:
        x = np.broadcast_to(np.asarray(x_gw, float), (len(Z),))[:, None]
        return np.hstack([x, Z[self.columns].to_numpy(float)])

    def fit(self, Z: pd.DataFrame, x_gw, y) -> GBMImpact:
        y = np.asarray(y, float)
        ok = np.isfinite(y)
        x = np.asarray(x_gw, float)[ok] if np.ndim(x_gw) else x_gw
        self.gbm_ = HistGradientBoostingRegressor(random_state=0, early_stopping=False, **self.params)
        w = weights(Z.loc[ok, "p0"], self.weighting)
        self.gbm_.fit(self._matrix(Z.loc[ok], x), y[ok], sample_weight=w)
        return self

    def predict(self, Z: pd.DataFrame, x_gw) -> np.ndarray:
        return self.gbm_.predict(self._matrix(Z, x_gw))


# ── Additive variant: delta = p^X - p0 in €/MWh (instead of the ratio y)
#
# Same z variables and same hyperparameters; only the target changes. Advantages: it also exists with
# p0 = 0 (and negative), does not blow up with p0 ~ 0, and the squared error on delta IS the price error, so
# no p0^2 weighting is needed. Without batteries it gives delta = 0 (ridge, by construction).
# fit() computes delta = fleet_price - p0 from Z (the learning table); the y argument (ratio) is ignored and
# only exists to keep the common interface. predict() returns delta.


class RidgeDelta(RidgeImpact):
    """delta = x a(z) + x^2 b(z), with x = GW / 10 and a, b linear in phi(z)."""

    name = "ridge_delta"
    target = "delta"

    def fit(self, Z: pd.DataFrame, x_gw, y=None) -> RidgeDelta:
        delta = Z["fleet_price"].to_numpy(float) - Z["p0"].to_numpy(float)
        phi = self._phi(Z, fit=True)
        self.ridge_ = Ridge(alpha=self.alpha, fit_intercept=False).fit(self._design(phi, x_gw), delta)
        return self

    def predict(self, Z: pd.DataFrame, x_gw) -> np.ndarray:
        return self._design(self._phi(Z, fit=False), x_gw) @ self.ridge_.coef_


class GBMDelta(GBMImpact):
    """HistGradientBoostingRegressor on (X, z) with target delta = p^X - p0."""

    name = "gbm_delta"
    target = "delta"

    def fit(self, Z: pd.DataFrame, x_gw, y=None) -> GBMDelta:
        delta = Z["fleet_price"].to_numpy(float) - Z["p0"].to_numpy(float)
        self.gbm_ = HistGradientBoostingRegressor(random_state=0, early_stopping=False, **self.params)
        self.gbm_.fit(self._matrix(Z, x_gw), delta)
        return self


def predicted_price(model, Z: pd.DataFrame, x_gw) -> np.ndarray:
    """Predicted price p^X: p0 + delta^ (delta models) or y^ * p0 (ratio models)."""
    pred = model.predict(Z, x_gw)
    p0 = Z["p0"].to_numpy(float)
    return p0 + pred if getattr(model, "target", "ratio") == "delta" else pred * p0


# ── Validation and metrics


def monthly_cv(t: pd.DataFrame, factories: dict) -> pd.DataFrame:
    """Out-of-sample predictions: each month is predicted by a model trained without that month.

    `factories`: {name: function without arguments returning a new model}. Returns one column y_<name> per
    model (every row, including p0 = 0) and the fold column (test month).
    """
    out = pd.DataFrame(index=t.index)
    out["fold"] = t["month"]
    months = t["month"].to_numpy()
    k = len(np.unique(months))
    for name, factory in factories.items():
        pred = np.full(len(t), np.nan)
        price = np.full(len(t), np.nan)
        for train, test in GroupKFold(n_splits=k).split(t, groups=months):
            m = factory().fit(t.iloc[train], t["gw"].to_numpy()[train], t["y"].to_numpy()[train])
            x = t["gw"].to_numpy()[test]
            pred[test] = m.predict(t.iloc[test], x)
            price[test] = predicted_price(m, t.iloc[test], x)
        p0 = t["p0"].to_numpy(float)
        # y_<name>: predicted ratio (for delta models, the implied one, NaN where p0 = 0)
        # p_<name>: predicted price p^X (always defined)
        if getattr(factory(), "target", "ratio") == "delta":
            pred = np.where(p0 != 0, price / np.where(p0 != 0, p0, 1), np.nan)
        out[f"y_{name}"] = pred
        out[f"p_{name}"] = price
    return out


def price_of(t: pd.DataFrame, preds: pd.DataFrame, name: str) -> np.ndarray:
    """Price predicted by a model: column p_<name> if it exists, y_<name> * p0 otherwise."""
    if f"p_{name}" in preds:
        return preds[f"p_{name}"].to_numpy(float)
    return preds[f"y_{name}"].to_numpy(float) * t["p0"].to_numpy(float)


def error_metrics(t: pd.DataFrame, preds: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    """Errors of each model: on y (where it exists) and on price p^ = y^ * p0 (every row)."""
    rows = []
    y = t["y"].to_numpy(float)
    ok = np.isfinite(y)
    pX, p0 = t["fleet_price"].to_numpy(float), t["p0"].to_numpy(float)
    low = np.abs(p0) < 5

    def mean(v):
        return float(np.mean(v)) if len(v) else np.nan

    for n in names:
        yh = preds[f"y_{n}"].to_numpy(float)
        e_y, e_p = yh[ok] - y[ok], price_of(t, preds, n) - pX
        rows.append({
            "model": n,
            "rmse_y": float(np.sqrt(np.mean(e_y**2))), "mae_y": float(np.mean(np.abs(e_y))),
            "median_abs_err_y": float(np.median(np.abs(e_y))),
            "mae_price_eur_mwh": float(np.mean(np.abs(e_p))),
            "rmse_price_eur_mwh": float(np.sqrt(np.mean(e_p**2))),
            "mae_price_p0_below_5": mean(np.abs(e_p[low])),
            "mae_price_p0_above_5": mean(np.abs(e_p[~low])),
        })
    return pd.DataFrame(rows)


def by_gw(t: pd.DataFrame, preds: pd.DataFrame, names: list[str], spread_hours: float) -> pd.DataFrame:
    """Per power: mean price, daily spread and fleet revenue, simulated and predicted.

    The predicted revenue values the fleet's simulated schedule (fleet_mw) at the predicted prices: it
    measures whether the model keeps the arbitrage value ENGIE sees, not just the mean price.
    """
    h = t["resolution_min"].to_numpy(float) / 60
    rows = []
    for g, idx in t.groupby("gw").groups.items():
        s = t.loc[idx]
        prices = {"simulated": s["fleet_price"].to_numpy(float), "no_impact": s["p0"].to_numpy(float)}
        for n in names:
            prices[n] = price_of(t, preds, n)[t.index.get_indexer(idx)]
        days = s["day"].nunique()
        for source, p in prices.items():
            sp = daily_spread(pd.DataFrame({"timestamp_utc": s["timestamp_utc"], "price_es": p,
                                            "resolution_min": s["resolution_min"]}), spread_hours)
            revenue = float(-(s["fleet_mw"].to_numpy(float) * p * h[idx]).sum())
            rows.append({"gw": g, "source": source, "mean_price": float(np.mean(p)),
                         f"spread_{spread_hours:g}h": float(sp.iloc[:, 1].mean()),
                         "revenue_eur_mw_day": revenue / (g * 1000) / days})
    return pd.DataFrame(rows)


# ── Stage 3: ENGIE forecast


def adjust_forecast(model, forecast: pd.DataFrame, gw, fundamentals: list[str]) -> pd.DataFrame:
    """p' = f^(t, X_s, z^E) * p^E for an ENGIE forecast.

    `forecast`: one row per quarter-hour with timestamp_utc, p_engie (€/MWh), the `fundamentals` columns,
    gas_mibgas_es and co2_eur_t (z^E, consistent with p_engie). `gw`: installed power X_s, a number or a
    series aligned with `forecast` (a PNIEC trajectory, for example).
    Returns timestamp_utc, gw, p_engie, y_hat and p_adjusted.
    """
    gw = np.broadcast_to(np.asarray(gw, float), (len(forecast),))
    df = (forecast.rename(columns={"p_engie": "p0"}).assign(_gw=gw)
          .sort_values("timestamp_utc").reset_index(drop=True))
    z = variables(df, fundamentals)
    x = df["_gw"].to_numpy(float)
    p = predicted_price(model, z, x)
    p0 = z["p0"].to_numpy(float)
    # y_hat: the ratio (ratio models) or the implied p'/p0, NaN where p0 = 0 (delta models)
    if getattr(model, "target", "ratio") == "delta":
        y_hat = p / np.where(p0 != 0, p0, np.nan)
    else:
        y_hat = model.predict(z, x)
    return pd.DataFrame({"timestamp_utc": z["timestamp_utc"], "gw": x, "p_engie": z["p0"],
                         "y_hat": y_hat, "p_adjusted": p})
