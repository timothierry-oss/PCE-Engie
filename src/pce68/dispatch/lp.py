"""Battery fleet scheduled by linear programming (LP) over the whole period.

Unlike pce68.dispatch.fleet (at most one cycle per day, day by day), here each tranche solves an LP over
all the periods at once, with a continuous state of charge: it can do several cycles a day, partial cycles,
or keep energy from one day to the next.

LP of 1 MW (the plan of a tranche of q MW is q times this one, because the tranche is a price taker):

    max  sum_t (d_t - c_t) p_t h_t  -  pen * sum_t (c_t + d_t) h_t
    s_t = s_{t-1} + eta * c_t * h_t - d_t * h_t          (losses on charging, as in battery.py)
    0 <= c_t <= 1 ;  0 <= d_t <= 1 ;  0 <= s_t <= D ;  s_0 = s_T = boundary_charge * D
    sum_t d_t h_t <= cycles * D

c = charging and d = discharging (MW), s = energy stored at the end of each period (MWh),
D = duration_hours, eta = round_trip_efficiency. Solved with HiGHS (scipy.optimize.linprog).

Assumptions (open to review; values in config/base.yaml, section simulation_lp):

* Perfect foresight over the whole period: the battery knows every price in advance. Overestimates the
  revenue and the effect on the price (in reality bids are placed the day before).
* Boundaries: fixed state of charge (50 %) at the start and at the end, so that the LP does not empty the
  battery "for free" at the end. The days at the edges are dropped from the results
  (scripts/06_simulate_lp.py).
* Cycle budget over the period: energy discharged <= cycles * D (1 cycle per day on average).
* Tiny penalty on charging and discharging: stops the LP from charging and discharging at the same time,
  which it would only want with negative prices.
* Tranches of step_mw placed one after the other: each sees the prices left by the previous ones and none
  is re-optimised afterwards (as in fleet.dispatch). Each tranche ignores its own effect on the price.
* The rest, as in pce68.data.curves: the other bids and the interconnection flows do not change.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.optimize import linprog

from pce68.data.curves import PreparedCurves
from pce68.dispatch.battery import Battery


def plan_lp(
    p: np.ndarray, h: np.ndarray, bat: Battery, cycles: float, boundary_charge: float = 0.5,
    penalty: float = 1e-3,
) -> tuple[float, np.ndarray, np.ndarray]:
    """Best plan of 1 MW over the whole period, at fixed prices `p`.

    Returns (margin, profile, stored): margin in €/MW without the penalty; profile in MW per period
    (positive = charging, extra demand; negative = discharging); stored = energy stored at the end of each
    period (MWh per MW).
    """
    p, h = np.asarray(p, float), np.asarray(h, float)
    n = len(p)
    dur, eta = bat.duration_hours, bat.round_trip_efficiency
    s0 = boundary_charge * dur

    # variables [c (n), d (n), s (n)]; linprog minimises the cost = -revenue + penalty
    cost = np.concatenate([h * (p + penalty), h * (penalty - p), np.zeros(n)])
    hd = sparse.diags(h)
    balance = sparse.hstack([-eta * hd, hd, sparse.identity(n) - sparse.eye(n, k=-1)], format="csr")
    b_balance = np.zeros(n)
    b_balance[0] = s0  # s_0 of the formulation: the charge before the first period
    cycles_row = sparse.hstack(
        [sparse.csr_matrix((1, n)), sparse.csr_matrix(h.reshape(1, -1)), sparse.csr_matrix((1, n))],
        format="csr",
    )
    bounds = [(0.0, 1.0)] * (2 * n) + [(0.0, dur)] * (n - 1) + [(s0, s0)]
    r = linprog(cost, A_ub=cycles_row, b_ub=[cycles * dur], A_eq=balance, b_eq=b_balance,
                bounds=bounds, method="highs")
    if r.status != 0:
        raise RuntimeError(f"the LP has no solution: {r.message}")
    profile = r.x[:n] - r.x[n:2 * n]
    profile[np.abs(profile) < 1e-9] = 0.0  # solver numerical noise
    margin = float(-(profile * p * h).sum())
    return margin, profile, r.x[2 * n:]


def dispatch_lp(
    curves: PreparedCurves, power_mw: float, bat: Battery, step_mw: float, cycles: float,
    boundary_charge: float = 0.5, penalty: float = 1e-3, snapshots_mw: list[float] | None = None,
) -> pd.DataFrame:
    """Splits a fleet of `power_mw` into tranches of `step_mw`, each scheduled with `plan_lp`.

    `curves` comes from curves.prepare or curves.prepare_days. After placing a tranche, only the prices of
    the periods where it charges or discharges are recomputed (the others do not change).

    Returns timestamp_utc, resolution_min, delta_mw (positive = charging, as curves.prices expects),
    stored_mwh (energy stored in the whole fleet at the end of each period) and price_eur_mwh with the
    fleet. Also:
    attrs["tranches"]: table per tranche (tranche, mw, active, margin_seen_eur_mw: the margin at the prices
    it saw when placed) and attrs["plans"]: profile of each tranche (MW per installed MW).

    Since no tranche is re-optimised, the first tranches of a large fleet are exactly the smaller fleet.
    With `snapshots_mw` (cumulative powers, multiples of `step_mw`) attrs["snapshots"] holds
    {mw: DataFrame delta_mw, stored_mwh, price_eur_mwh}, the state after placing that power: a single
    simulation gives a whole grid of fleets.
    """
    if step_mw <= 0:
        raise ValueError("step_mw must be positive")
    wanted = sorted(float(x) for x in (snapshots_mw or []))
    if any(x <= 0 or x > power_mw + 1e-9 for x in wanted):
        raise ValueError("each snapshot must be between 0 (excluded) and power_mw")
    snapshots = {}
    periods = curves.periods
    n = len(periods)
    h = periods["resolution_min"].to_numpy(float) / 60.0
    delta, stored = np.zeros(n), np.zeros(n)
    p = curves.prices(delta)

    plans, tranches = [], []
    remaining = float(power_mw)
    while remaining > 1e-9:
        q = min(step_mw, remaining)
        remaining -= q
        margin, profile, s = plan_lp(p, h, bat, cycles, boundary_charge, penalty)
        active = margin > 0
        if active:
            delta += q * profile
            stored += q * s
            changed = np.flatnonzero(profile)
            p[changed] = curves.prices(delta, changed)
        else:  # idle: keeps its boundary charge over the whole period
            profile = np.zeros(n)
            stored += q * boundary_charge * bat.duration_hours
        plans.append(profile)
        tranches.append({"tranche": len(tranches) + 1, "mw": q, "active": active,
                         "margin_seen_eur_mw": margin})
        placed = float(power_mw) - remaining
        for x in wanted:
            if x not in snapshots and placed >= x - 1e-9:
                if abs(placed - x) > 1e-6:
                    raise ValueError(f"the {x:g} MW snapshot does not fall at the end of a "
                                     f"{step_mw:g} MW tranche")
                snapshots[x] = pd.DataFrame({"delta_mw": delta.copy(), "stored_mwh": stored.copy(),
                                             "price_eur_mwh": p.copy()})

    out = periods.reset_index(drop=True).assign(delta_mw=delta, stored_mwh=stored, price_eur_mwh=p.copy())
    out.attrs["tranches"] = pd.DataFrame(tranches)
    out.attrs["plans"] = np.array(plans)
    out.attrs["snapshots"] = snapshots
    return out
