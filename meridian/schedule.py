"""The checking function: the only code that computes a time.

simulate_day plays one driver's day forward and reports every time, every broken rule,
the late minutes and the drive minutes. It never stops early and never raises; callers
decide what a violation means.

Shared conventions:
- T is the travel matrix in whole minutes. Index 0 is the pharmacy, index i is order i.
- orders maps a matrix index to its Order (ready_at and promised_by already filled).
- A run is a list of order indices in stop order; a day is a list of runs.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from meridian.models import Driver, Metrics, Order
from meridian.settings import PlanConfig

Matrix = Sequence[Sequence[int]]


class StopTime(NamedTuple):
    order: int  # matrix index
    arrive: int
    delivered: int  # arrive + service
    late: int


@dataclass
class DayResult:
    stops: list[StopTime] = field(default_factory=list)  # flat, in day order
    departures: list[int] = field(default_factory=list)  # one per run
    returns: list[int] = field(default_factory=list)  # one per run
    late: int = 0
    drive: int = 0
    violations: list[tuple] = field(default_factory=list)


def simulate_day(
    driver: Driver,
    runs: Sequence[Sequence[int]],
    T: Matrix,
    orders: Mapping[int, Order],
    cfg: PlanConfig,
    service: Mapping[int, int] | None = None,  # per-stop override, used by the simulator
    start: int | None = None,  # replan passes the time the driver is free again
) -> DayResult:
    day = DayResult()
    t = driver.shift_start if start is None else start

    for run in runs:
        if sum(orders[i].size for i in run) > driver.capacity:
            day.violations.append(("CAPACITY", tuple(run)))

        # Wait for the last order to be packed, then load.
        ready = max(orders[i].ready_at for i in run)
        depart = max(t, ready) + cfg.load_run + cfg.load_order * len(run)
        day.departures.append(depart)

        t, pos = depart, 0
        for i in run:
            t += T[pos][i]
            day.drive += T[pos][i]
            arrive = t
            t += service[i] if service else cfg.service
            order = orders[i]
            if order.refrigerated and t - depart > cfg.fridge_limit - cfg.fridge_buffer:
                day.violations.append(("FRIDGE", i))
            late = max(0, t - order.promised_by)
            day.late += late
            day.stops.append(StopTime(i, arrive, t, late))
            pos = i

        t += T[pos][0]  # back to the pharmacy
        day.drive += T[pos][0]
        day.returns.append(t)
        if t > driver.shift_end:
            day.violations.append(("SHIFT_END", tuple(run)))

    return day


def plan_cost(days: Sequence[DayResult], unassigned: int) -> tuple[int, int, int]:
    """The objective: compared as a tuple, so fewer unassigned always wins first."""
    return unassigned, sum(d.late for d in days), sum(d.drive for d in days)


def metrics(days: Sequence[DayResult], orders: Mapping[int, Order], unassigned: int) -> Metrics:
    stops = [s for d in days for s in d.stops]
    drive = sum(d.drive for d in days)
    delivered = len(stops)
    waits = [s.delivered - orders[s.order].placed_at for s in stops]
    return Metrics(
        total_drive_min=drive,
        late_count=sum(1 for s in stops if s.late > 0),
        avg_delivery_min=round(sum(waits) / delivered, 1) if delivered else 0.0,
        unassigned_count=unassigned,
        delivered=delivered,
        drive_per_delivery=round(drive / delivered, 1) if delivered else 0.0,
    )
