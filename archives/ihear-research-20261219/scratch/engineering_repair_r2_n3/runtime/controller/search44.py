"""Candidate ordering and admission for the finite-budget and full solvers."""
import os
from time import monotonic_ns

import numpy as np
from scipy.optimize import minimize
import isolated_worker as worker


def search(grid, lo, hi, score, rank, admit, row, start):
    limited = os.environ.get("P44_SEARCH", "full") == "anytime"
    # The caller supplies a host-clock deadline. Scientific uses a measured
    # time budget per decision, with its simulation clock left untouched.
    hard = worker.deadline_ns
    if limited and hard is None:
        hard = start + int(float(os.environ.get("P44_POLICY_MS", "35")) * 1e6)
    original = worker.deadline_ns
    worker.deadline_ns = hard
    grid_cost = score(grid)[0]
    seed = grid[np.argmin(grid_cost)]
    bounds = list(zip(lo, hi))
    incumbent = None
    candidates_tried = {}
    def select(pool):
        nonlocal incumbent
        worker.check_budget()
        values = score(pool)
        order = rank(pool, values)
        row["pool"] = len(pool)
        row["range_N"] = float(np.ptp(values[1]))
        for place, ix in enumerate(order):
            worker.check_budget()
            z = pool[ix]
            key = tuple(z)
            if key not in candidates_tried:
                candidates_tried[key] = admit(z)
            packet = candidates_tried[key]
            if packet is None:
                continue
            if incumbent is None:
                row["first_cert_ns"] = monotonic_ns()
                row["first_cert_ms"] = (row["first_cert_ns"] - start) / 1e6
            incumbent = packet
            row.update(mode="MPC", z=z.tolist(), pred=float(values[1][ix]),
                       cost=float(values[0][ix]), progress=float(values[4][ix]),
                       ra=float(values[2][ix]), rj=float(values[3][ix]),
                       rank=place, terminal=False)
            return
    try:
        if limited:
            select(grid)
            if incumbent is None:
                return None
            # Keep the first proof if refinement cannot finish. Do not use a
            # partially optimized iterate. Reserve time for encoding and maps.
            if os.getenv("P44_GRID_ONLY") or hard - monotonic_ns() < (40_000_000 if os.getenv('P44_OWNER') else 20_000_000):
                row["refinement"] = "insufficient_slack"
                return incumbent
            worker.deadline_ns = hard - (14_000_000 if os.getenv('P44_OWNER') else 7_000_000)
        def objective(z):
            worker.check_budget()
            return score(z)[0][0]
        opt = minimize(objective, seed, method="L-BFGS-B", bounds=bounds,
                       options={"ftol":1e-13,"gtol":1e-9,"maxiter":8 if limited else 18})
        row["solver"] = bool(opt.success)
        pool = np.unique(np.vstack([grid,np.clip(opt.x,lo,hi)]),axis=0) if opt.success else grid
        select(pool)
        row["refinement"] = "finished" if opt.success else "solver_limit"
    except TimeoutError:
        if incumbent is None:
            raise
        row["refinement"] = "deadline_with_incumbent"
    finally:
        worker.deadline_ns = original
    return incumbent
