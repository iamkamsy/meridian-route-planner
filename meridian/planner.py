"""Runs a strategy end to end: fill defaults, set aside impossible orders, build, respond."""

from collections.abc import Callable
from typing import Literal

import numpy as np

from meridian import baseline, construct
from meridian.models import Order, PlanRequest, PlanResponse, Reason, Run, Stop, Unassigned
from meridian.schedule import metrics as compute_metrics
from meridian.schedule import simulate_day
from meridian.settings import PlanConfig

Strategy = Literal["baseline", "greedy"]
Travel = Callable[[list[tuple[float, float]]], np.ndarray]  # (lat, lng) points -> minutes

BUILDERS = {"baseline": baseline.build, "greedy": construct.build}


def plan(request: PlanRequest, strategy: Strategy, travel: Travel, cfg: PlanConfig) -> PlanResponse:
    points = [(request.pharmacy.lat, request.pharmacy.lng)]
    points += [(o.lat, o.lng) for o in request.orders]
    T = travel(points).tolist()  # plain ints: faster to index than numpy in the hot loop

    drivers = sorted(request.drivers, key=lambda d: d.id)
    orders, todo, unassigned = prepare(request, T, cfg)
    days, no_room = BUILDERS[strategy](drivers, todo, T, orders, cfg)
    unassigned += [Unassigned(order_id=orders[i].id, reason="NO_ROOM_LEFT") for i in no_room]

    runs, results = [], []
    for d in drivers:
        day = simulate_day(d, days[d.id], T, orders, cfg)
        results.append(day)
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

    return PlanResponse(
        runs=runs,
        unassigned=unassigned,
        metrics=compute_metrics(results, orders, len(unassigned)),
    )


def prepare(
    request: PlanRequest, T: list[list[int]], cfg: PlanConfig
) -> tuple[dict[int, Order], list[int], list[Unassigned]]:
    """Fill ready_at and promised_by, then split orders into plannable and never-servable."""
    orders = {}
    for i, o in enumerate(request.orders, start=1):  # matrix index 0 is the pharmacy
        ready = o.placed_at + cfg.prep if o.ready_at is None else o.ready_at
        promised = o.promised_by
        if promised is None:
            promised = ready + T[0][i] + cfg.service + cfg.promise_slack
        orders[i] = o.model_copy(update={"ready_at": ready, "promised_by": promised})

    todo, unassigned = [], []
    for i in orders:
        reason = _never_servable(i, request.drivers, T, orders, cfg)
        if reason:
            unassigned.append(Unassigned(order_id=orders[i].id, reason=reason))
        else:
            todo.append(i)
    return orders, todo, unassigned


def _never_servable(i, drivers, T, orders, cfg) -> Reason | None:
    """Why order i can't be served even as a driver's only order, or None if it can."""
    if all(orders[i].size > d.capacity for d in drivers):
        return "EXCEEDS_ALL_CAPACITY"
    solo = [simulate_day(d, [[i]], T, orders, cfg) for d in drivers]
    if any(not day.violations for day in solo):
        return None
    # A direct trip's fridge time is the same for every driver.
    if any(v[0] == "FRIDGE" for v in solo[0].violations):
        return "REFRIGERATED_UNREACHABLE"
    return "NO_SHIFT_FITS"
