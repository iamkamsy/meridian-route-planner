"""Runs a strategy end to end: fill defaults, set aside impossible orders, build, respond.

plan() chains the steps below. replan.py reuses the same steps on the orders still in play.
"""

from collections.abc import Callable
from typing import Literal

import numpy as np

from meridian import baseline, construct, improve
from meridian.models import Order, PlanRequest, PlanResponse, Reason, Run, Stop, Unassigned
from meridian.schedule import DayResult, simulate_day
from meridian.schedule import metrics as compute_metrics
from meridian.settings import PlanConfig

Strategy = Literal["baseline", "greedy", "full"]
Travel = Callable[[list[tuple[float, float]]], np.ndarray]  # (lat, lng) points -> minutes
Day = list[list[int]]


def full(drivers, todo, T, orders, cfg, start) -> tuple[dict[str, Day], list[int]]:
    days, no_room = construct.build(drivers, todo, T, orders, cfg, start)
    return improve.improve(days, no_room, drivers, T, orders, cfg, start)


BUILDERS = {"baseline": baseline.build, "greedy": construct.build, "full": full}


def plan(request: PlanRequest, strategy: Strategy, travel: Travel, cfg: PlanConfig) -> PlanResponse:
    T = travel(points(request)).tolist()  # plain ints: faster to index than numpy in the hot loop
    orders = fill_defaults(request, T, cfg)
    drivers = sorted(request.drivers, key=lambda d: d.id)
    days, results, unassigned = solve(drivers, orders, list(orders), strategy, T, cfg, start={})
    return PlanResponse(
        runs=to_runs(drivers, days, results, orders),
        unassigned=unassigned,
        metrics=compute_metrics(results, orders, len(unassigned)),
    )


def points(request: PlanRequest) -> list[tuple[float, float]]:
    """Matrix points: the pharmacy at index 0, then each order in request order."""
    return [(request.pharmacy.lat, request.pharmacy.lng)] + [(o.lat, o.lng) for o in request.orders]


def fill_defaults(request: PlanRequest, T: list[list[int]], cfg: PlanConfig) -> dict[int, Order]:
    """Each order by matrix index, with ready_at and promised_by filled where missing."""
    orders = {}
    for i, o in enumerate(request.orders, start=1):  # matrix index 0 is the pharmacy
        ready = o.placed_at + cfg.prep if o.ready_at is None else o.ready_at
        promised = o.promised_by
        if promised is None:
            promised = ready + T[0][i] + cfg.service + cfg.promise_slack
        orders[i] = o.model_copy(update={"ready_at": ready, "promised_by": promised})
    return orders


def solve(
    drivers, orders, pool, strategy, T, cfg, start
) -> tuple[dict[str, Day], list[DayResult], list[Unassigned]]:
    """Plan the orders in pool. drivers sorted by ID; start maps driver ID to free-again minute."""
    todo, unassigned = [], []
    for i in pool:
        reason = _never_servable(i, drivers, T, orders, cfg, start)
        if reason:
            unassigned.append(Unassigned(order_id=orders[i].id, reason=reason))
        else:
            todo.append(i)

    days, no_room = BUILDERS[strategy](drivers, todo, T, orders, cfg, start)
    unassigned += [Unassigned(order_id=orders[i].id, reason="NO_ROOM_LEFT") for i in no_room]
    results = [simulate_day(d, days[d.id], T, orders, cfg, start=start.get(d.id)) for d in drivers]
    return days, results, unassigned


def to_runs(drivers, days, results, orders) -> list[Run]:
    """Turn each driver's simulated day into response Runs, numbered from 1."""
    runs = []
    for d, day in zip(drivers, results, strict=True):
        stops = iter(day.stops)
        for n, run in enumerate(days[d.id]):
            run_stops = [next(stops) for _ in run]
            runs.append(
                Run(
                    driver_id=d.id,
                    run_no=n + 1,
                    departure=day.departures[n],
                    return_at=day.returns[n],
                    stops=[
                        Stop(
                            order_id=orders[s.order].id,
                            eta=s.arrive,
                            delivered_at=s.delivered,
                            late_min=s.late,
                        )
                        for s in run_stops
                    ],
                )
            )
    return runs


def _never_servable(i, drivers, T, orders, cfg, start) -> Reason | None:
    """Why order i can't be served even as a driver's only order, or None if it can."""
    if all(orders[i].size > d.capacity for d in drivers):
        return "EXCEEDS_ALL_CAPACITY"
    solo = [simulate_day(d, [[i]], T, orders, cfg, start=start.get(d.id)) for d in drivers]
    if any(not day.violations for day in solo):
        return None
    # A direct trip's fridge time is the same for every driver.
    if any(v[0] == "FRIDGE" for v in solo[0].violations):
        return "REFRIGERATED_UNREACHABLE"
    return "NO_SHIFT_FITS"
