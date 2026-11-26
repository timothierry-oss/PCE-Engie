"""Response of the price to the batteries' net power, learned from OMIE's curves.

Idea: the LP (pce68.dispatch.lp) decides WHEN to charge and discharge and respects the physical constraints
(energy, power, cycles); what it cannot know without curves is HOW MUCH the price moves. That part is learned
here, once, from past curves, and applied to a price forecast without curves (pce68.dispatch.equilibrium
combines them).

For each period i of some curves and each level d (net MW: positive = charging = extra demand, negative =
discharging = extra supply) the EXACT effect on the price is computed, delta_i(d) = price_i(d) - price_i(0),
with `PreparedCurves.prices` (same assumption as the simulator: the other bids and the flows do not change).
A HistGradientBoostingRegressor learns delta = g(d, z) with the z variables of pce68.model.impact, INCREASING
in d (more extra demand never lowers the price). `evaluator` returns g(d, z) - g(0, z): zero without
batteries by construction.

Assumptions and limits (open to review):

* The response is continuous and piecewise linear between the training levels (see `evaluator`).
* The response is STATIC: it depends on the net power of the period itself, not on the neighbouring hours
  (as in the curves: the price of a period only depends on its own delta).
* It does not depend on the battery duration: it is learned from shifts of d MW, not from fleets. Only the
  end-to-end validation (scripts/13_price_response.py against the simulator) used 2 h fleets.
* Learned only from October 2025 to November 2026 (quarter-hour periods with curves): outside that domain of
  z the trees extrapolate flat.
* The level d is the WHOLE fleet's: batteries are not told apart (all price takers facing the price left by
  the fleet).

Damping factor alpha (`damped`, config response.damping): the learned response g is multiplied by alpha in
(0, 1]. It stands for the existing flexibility that would react to the batteries and that the curves keep
fixed (pumped hydro, hydro, curtailment, interconnections): with it, the batteries move the price less.
alpha = 1 is the curve-based response; 0.75 and 0.5 are a SENSITIVITY, not an estimate of that flexibility.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from pce68.data.curves import PreparedCurves


def response_table(curves: PreparedCurves, levels_mw, p0: np.ndarray | None = None,
                   progress=None) -> tuple[np.ndarray, np.ndarray]:
    """(p0, dp): price without batteries (n,) and exact effect on the price of each level (n, L)."""
    p0 = curves.prices() if p0 is None else np.asarray(p0, float)
    n = len(p0)
    dp = np.zeros((n, len(levels_mw)))
    for j, d in enumerate(levels_mw):
        if d != 0:
            dp[:, j] = curves.prices(np.full(n, float(d))) - p0
        if progress:
            progress(j + 1, len(levels_mw), d)
    return p0, dp


class PriceResponse:
    """price delta = g(d, z), increasing in d (HistGradientBoosting)."""

    def __init__(self, columns: list[str], **params):
        self.columns, self.params = list(columns), params

    def _base(self, Z: pd.DataFrame) -> np.ndarray:
        return Z[self.columns].to_numpy(float)

    def fit(self, Z: pd.DataFrame, levels_mw, dp: np.ndarray) -> PriceResponse:
        base = self._base(Z)
        n, k = dp.shape
        self.levels_ = np.asarray(levels_mw, float)
        X = np.hstack([np.repeat(self.levels_, n)[:, None], np.tile(base, (k, 1))])
        self.gbm_ = HistGradientBoostingRegressor(
            random_state=0, early_stopping=False, monotonic_cst=[1] + [0] * base.shape[1], **self.params)
        self.gbm_.fit(X, dp.T.reshape(-1))
        return self

    def evaluator(self, Z: pd.DataFrame):
        """Function d_mw (one per row of Z) -> effect on the price (€/MWh); it is 0 when d = 0.

        The trees respond in steps; here they are evaluated at the training levels and INTERPOLATED linearly
        between them: the response is continuous and increasing, like the real curves (thousands of small
        bids). With steps the equilibrium would fall in the jumps, where the price is not defined. Outside
        [min, max] of the levels the value at the edge is kept.
        """
        base = self._base(Z)
        n, lev = len(base), self.levels_
        G = np.stack([self.gbm_.predict(np.hstack([np.full((n, 1), lv), base])) for lv in lev], axis=1)
        i0 = int(np.argmin(np.abs(lev)))
        G = G - G[:, i0:i0 + 1]                                      # zero without batteries
        G[:, i0:] = np.maximum.accumulate(G[:, i0:], axis=1)         # monotonicity: noise of the trees
        G[:, :i0 + 1] = np.minimum.accumulate(G[:, :i0 + 1][:, ::-1], axis=1)[:, ::-1]
        rows = np.arange(n)

        def evaluate(d_mw) -> np.ndarray:
            d = np.clip(np.broadcast_to(np.asarray(d_mw, float), (n,)), lev[0], lev[-1])
            k = np.clip(np.searchsorted(lev, d, side="right") - 1, 0, len(lev) - 2)
            w = (d - lev[k]) / (lev[k + 1] - lev[k])
            return G[rows, k] * (1 - w) + G[rows, k + 1] * w

        return evaluate


def damped(evaluator, alpha: float):
    """Response `evaluator` scaled by `alpha` in [0, 1] (sensitivity to flexibility left out of the curves).

    alpha = 1 returns the evaluator itself; alpha = 0 is a fleet that does not move prices.
    """
    alpha = float(alpha)
    if not 0 <= alpha <= 1:
        raise ValueError(f"the damping factor must be in [0, 1], not {alpha}")
    if alpha == 1:
        return evaluator
    return lambda d_mw: alpha * evaluator(d_mw)
