"""Battery fleet in equilibrium with the price: LP (physical constraints) + price response.

`plan_lp` (pce68.dispatch.lp) gives the best plan of a battery at FIXED prices. Here the prices depend on
the fleet itself: p_t = p0_t + g_t(d_t), with d_t the fleet's net power (MW, positive = charging) and g the
price response (pce68.model.response, or any function d -> €/MWh). The equilibrium, with batteries as price
takers facing the price left by the whole fleet, is the fixed point

    d = X * plan_lp(p0 + g(d))

found by averaging successive plans (method of successive averages, step 1/k): an average of feasible plans
is feasible, so the final plan respects energy, power and cycles. Without damping, the LP jumps from one
extreme to the other between iterations.

Convergence diagnostic: `gap_rel` = (revenue of the best plan at the final price - revenue of the final
plan) / revenue of the best plan. 0 = nobody wants to change plan = equilibrium.

Assumptions (those of pce68.dispatch.lp, plus): perfect foresight; the response only depends on the power of
the period itself; the fleet is a single price-taking agent (it does not internalise its own effect on the
price: real batteries do not coordinate their bids either).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.optimize import linprog

from pce68.dispatch.battery import Battery
from pce68.dispatch.lp import plan_lp


@dataclass
class Equilibrium:
    d_mw: np.ndarray                       # fleet net power per period (positive = charging)
    price: np.ndarray                      # p0 + g(d): price with the fleet
    revenue_eur: float                     # -sum d * price * h
    gap_rel: float                         # see the module header
    history: list[float] = field(default_factory=list)  # largest change of d / power at each iteration


def fleet_equilibrium(p0, h, evaluator, power_mw: float, bat: Battery, cycles: float,
                      boundary_charge: float = 0.5, penalty: float = 1e-3,
                      iterations: int = 12) -> Equilibrium:
    """Plan of the `power_mw` fleet in equilibrium with the `evaluator` response (see the module header)."""
    p0, h = np.asarray(p0, float), np.asarray(h, float)
    d = np.zeros(len(p0))
    history = []
    for k in range(1, iterations + 1):
        _, profile, _ = plan_lp(p0 + evaluator(d), h, bat, cycles, boundary_charge, penalty)
        new = power_mw * profile
        step = new - d
        d = d + step / k
        history.append(float(np.abs(step).max() / power_mw / k))
    price = p0 + evaluator(d)
    best_margin, profile, _ = plan_lp(price, h, bat, cycles, boundary_charge, penalty)
    best = power_mw * best_margin
    own = float(-(d * price * h).sum())
    gap = (best - own) / best if best > 1e-9 else 0.0
    return Equilibrium(d, price, own, float(gap), history)


def segments(power_mw: float, step_mw: float) -> tuple[np.ndarray, np.ndarray]:
    """Power tranches (widths and midpoints, MW) from 0 to `power_mw`, at most `step_mw` wide."""
    n = max(1, int(np.ceil(power_mw / step_mw - 1e-9)))
    edges = np.linspace(0.0, power_mw, n + 1)
    return np.diff(edges), (edges[:-1] + edges[1:]) / 2


def exact_equilibrium(p0, h, charge_price: np.ndarray, discharge_price: np.ndarray, widths: np.ndarray,
                      bat: Battery, cycles: float, boundary_charge: float = 0.5, penalty: float = 1e-3
                      ) -> tuple[np.ndarray, float]:
    """Equilibrium in ONE LP (no iterations), for a price response increasing in the net power.

    If batteries are price takers facing the price p(d) = p0 + g(d) left by the fleet and g is increasing,
    the equilibrium is the minimum of  Phi(d) = sum_t h_t [p0_t d_t + integral_0^{d_t} g_t]  over the
    feasible plans (potential game): the derivative of Phi in d_t is p(d_t). With g piecewise constant, Phi
    is piecewise linear and convex, so it is an LP: the charging of each period is split into tranches j
    (width `widths[j]`, MW) whose marginal cost is the price that tranche leaves, `charge_price[t, j]` (non
    decreasing in j), and likewise for discharging, `discharge_price[t, j]` (non increasing in j). Convexity
    fills the tranches in order without imposing it. Same energy, power and cycle constraints as
    pce68.dispatch.lp, for a fleet of sum(widths) MW.

    Returns (d_mw per period, positive = charging; LP value). The real revenue is computed with the price
    p0 + g(d), not with the LP value (which is the potential, not the revenue).
    """
    p0, h = np.asarray(p0, float), np.asarray(h, float)
    n, J = len(p0), len(widths)
    X = float(np.sum(widths))
    dur, eta = bat.duration_hours, bat.round_trip_efficiency
    s0 = boundary_charge * dur * X
    # variables: [x (n*J, charging per tranche), y (n*J, discharging per tranche), s (n)]
    hj = np.repeat(h, J).reshape(n, J)
    cost = np.concatenate([(hj * (charge_price + penalty)).ravel(),
                           (hj * (penalty - discharge_price)).ravel(), np.zeros(n)])
    sum_j = sparse.kron(sparse.identity(n), np.ones((1, J)), format="csr")   # (n, n*J): sum over tranches
    hd = sparse.diags(h)
    balance = sparse.hstack([-eta * hd @ sum_j, hd @ sum_j,
                             sparse.identity(n) - sparse.eye(n, k=-1)], format="csr")
    b_balance = np.zeros(n)
    b_balance[0] = s0
    cycles_row = sparse.hstack([sparse.csr_matrix((1, n * J)), sparse.csr_matrix(hj.reshape(1, -1)),
                                sparse.csr_matrix((1, n))], format="csr")
    widths_n = np.tile(np.asarray(widths, float), n)
    bounds = ([(0.0, a) for a in widths_n] * 2 + [(0.0, dur * X)] * (n - 1) + [(s0, s0)])
    r = linprog(cost, A_ub=cycles_row, b_ub=[cycles * dur * X], A_eq=balance, b_eq=b_balance,
                bounds=bounds, method="highs")
    if r.status != 0:
        raise RuntimeError(f"the equilibrium LP has no solution: {r.message}")
    x, y = r.x[:n * J].reshape(n, J), r.x[n * J:2 * n * J].reshape(n, J)
    d = x.sum(axis=1) - y.sum(axis=1)
    d[np.abs(d) < 1e-9] = 0.0
    return d, float(r.fun)


HORIZONS = ("month", "day")


def monthly_equilibrium(p0, h, months, days, evaluator_for, fleets_mw: dict[str, np.ndarray], step_mw: float,
                        bat: Battery, boundary_charge: float = 0.5, penalty: float = 1e-3, progress=None,
                        horizon: str = "month"):
    """`exact_equilibrium` LPs per month and per fleet (constant power or a trajectory).

    `months`, `days`: month label and local day of each period. `evaluator_for(idx)`: price response for
    the periods `idx` (called once per month, shared by the fleets). `fleets_mw`: {name: installed MW in each
    month, in the order of pd.unique(months)}.

    `horizon`: "month" = one LP per month (perfect foresight over the month, energy can move between days;
    cycle budget max_cycles_per_year * days / 365, charge `boundary_charge` at the month's ends). "day" = one
    LP per day (only the next day's prices are known, as in the day-ahead market; budget
    max_cycles_per_year / 365 and charge `boundary_charge` at the start and end of EVERY day). Diagnostics
    stay per month in both cases.

    Returns (results, price_taker, diagnostics):
    results = {name: (d_mw, price)} per period; price_taker = profile of 1 MW that does not move prices;
    diagnostics = one row per (month, fleet): installed_mw, revenue_eur (at the final price), best_revenue_eur
    (best plan at that price), gap_pct and gap_eur_mw_day (how much a MW could still gain by changing plan).
    """
    if horizon not in HORIZONS:
        raise ValueError(f"horizon {horizon!r}: expected one of {HORIZONS}")
    p0, h = np.asarray(p0, float), np.asarray(h, float)
    months, days = np.asarray(months), np.asarray(days)
    labels = list(pd.unique(months))
    for name, mw in fleets_mw.items():
        if len(mw) != len(labels):
            raise ValueError(f"fleet {name!r}: {len(mw)} monthly values for {len(labels)} months")
    results = {name: (np.zeros(len(p0)), p0.copy()) for name in fleets_mw}
    price_taker = np.zeros(len(p0))
    rows = []
    for k, m in enumerate(labels):
        idx = np.flatnonzero(months == m)
        ndays = len(set(days[idx]))
        # LP blocks (positions within idx) and the cycle budget of each
        blocks = ([np.arange(len(idx))] if horizon == "month"
                  else [np.flatnonzero(days[idx] == x) for x in pd.unique(days[idx])])
        budget = [bat.max_cycles_per_year * len(set(days[idx[b]])) / 365 for b in blocks]
        for b, cycles in zip(blocks, budget, strict=True):
            _, price_taker[idx[b]], _ = plan_lp(p0[idx[b]], h[idx[b]], bat, cycles, boundary_charge, penalty)
        ev = evaluator_for(idx)
        for name, mw_by_month in fleets_mw.items():
            mw = float(mw_by_month[k])
            d, price = results[name]
            if mw <= 0:
                rows.append({"month": m, "fleet": name, "installed_mw": 0.0, "revenue_eur": 0.0,
                             "best_revenue_eur": 0.0, "gap_pct": 0.0, "gap_eur_mw_day": 0.0})
                continue
            widths, midpoints = segments(mw, step_mw)
            pc, pdis = marginal_prices(p0[idx], ev, midpoints)
            for b, cycles in zip(blocks, budget, strict=True):
                d[idx[b]], _ = exact_equilibrium(p0[idx[b]], h[idx[b]], pc[b], pdis[b], widths, bat, cycles,
                                                 boundary_charge, penalty)
            price[idx] = p0[idx] + ev(d[idx])
            best = sum(mw * plan_lp(price[idx[b]], h[idx[b]], bat, cycles, boundary_charge, penalty)[0]
                       for b, cycles in zip(blocks, budget, strict=True))
            own = float(-(d[idx] * price[idx] * h[idx]).sum())
            gap_pct = 100 * (best - own) / best if best > 1e-9 else 0.0
            rows.append({"month": m, "fleet": name, "installed_mw": mw, "revenue_eur": own,
                         "best_revenue_eur": best, "gap_pct": gap_pct,
                         "gap_eur_mw_day": (best - own) / mw / ndays})
        if progress:
            progress(k + 1, len(labels))
    return results, price_taker, pd.DataFrame(rows)


def marginal_prices(p0, evaluator, midpoints_mw) -> tuple[np.ndarray, np.ndarray]:
    """Prices (n, J) left by each charging and discharging tranche, for `exact_equilibrium`.

    `evaluator`: d_mw (one per period) -> effect on the price. Monotonicity is enforced (charging does not
    get cheaper with the tranche, discharging does not get dearer) to absorb the model's numerical noise.
    """
    p0 = np.asarray(p0, float)
    n = len(p0)
    charge = np.stack([p0 + evaluator(np.full(n, float(m))) for m in midpoints_mw], axis=1)
    discharge = np.stack([p0 + evaluator(np.full(n, -float(m))) for m in midpoints_mw], axis=1)
    return np.maximum.accumulate(charge, axis=1), np.minimum.accumulate(discharge, axis=1)
