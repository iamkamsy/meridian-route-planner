"""Replays a finished plan many times with real-world noise: slower legs and slow handoffs.

The runs and stop order stay fixed and only the times change. The noise goes in through
simulate_day's inputs (a perturbed matrix and per-stop service times), so its loop is the
only one that computes a time, and a late return still pushes back the driver's next run.
Randomness lives here behind an explicit seed; the solver itself stays deterministic.
"""

from dataclasses import replace
from typing import NamedTuple

import numpy as np

from meridian.models import PlanRequest, PlanResponse
from meridian.planner import fill_defaults
from meridian.schedule import simulate_day
from meridian.settings import PlanConfig


class Replay(NamedTuple):
    fridge_breach_rate: float  # share of replays with at least one stop over the real limit
    expected_late: float  # mean late stops per replay
    p95_worst_late: float  # 95th percentile of each replay's worst lateness, in minutes


def replay(
    request: PlanRequest,
    response: PlanResponse,
    T: np.ndarray,
    cfg: PlanConfig,
    n: int = 500,
    seed: int = 0,
    sigma: float = 0.2,  # lognormal spread of each leg: median 1, delays likelier than speedups
    service_sd: float = 1.0,  # handoff minutes vary around cfg.service
    slow_share: float = 0.1,  # share of stops where the customer is slow to answer...
    slow_extra: int = 5,  # ...adding this many minutes
) -> Replay:
    rng = np.random.default_rng(seed)
    orders = fill_defaults(request, T.tolist(), cfg)
    index = {o.id: i for i, o in orders.items()}
    drivers = {d.id: d for d in request.drivers}
    days = {d: [] for d in drivers}
    for run in response.runs:
        days[run.driver_id].append([index[s.order_id] for s in run.stops])

    # A breach is judged against the letter's limit itself, not the planner's buffered target.
    real = replace(cfg, fridge_buffer=0)
    breaches, late_counts, worst = 0, [], []
    for _ in range(n):
        noisy_T = np.rint(T * rng.lognormal(0, sigma, T.shape)).astype(int).tolist()
        service = np.rint(rng.normal(cfg.service, service_sd, len(orders) + 1)).clip(1)
        service += slow_extra * (rng.random(len(orders) + 1) < slow_share)
        service = service.astype(int).tolist()

        results = [simulate_day(drivers[d], days[d], noisy_T, orders, real, service) for d in days]
        lates = [s.late for day in results for s in day.stops]
        breaches += any(v[0] == "FRIDGE" for day in results for v in day.violations)
        late_counts.append(sum(late > 0 for late in lates))
        worst.append(max(lates, default=0))

    return Replay(breaches / n, float(np.mean(late_counts)), float(np.percentile(worst, 95)))
