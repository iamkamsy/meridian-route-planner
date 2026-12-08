"""Local search after construction: 2-opt, relocate and re-insert.

Each pass runs the three moves in turn. A move is kept only if the plan's cost
(unassigned, late, drive) strictly drops, so the search can't cycle and full is never
worse than greedy. Drivers come sorted by ID and orders are scanned in ID order, so the
same input always gives the same plan. Every candidate is priced by simulate_day.
"""

import logging

from meridian.construct import best_insertion
from meridian.schedule import simulate_day

Day = list[list[int]]
log = logging.getLogger(__name__)


def improve(days, no_room, drivers, T, orders, cfg, start) -> tuple[dict[str, Day], list[int]]:
    """Improve construction's days until a pass changes nothing, or cfg.max_passes passes."""
    days, no_room = dict(days), list(no_room)
    cost = {}  # (late, drive) of each driver's current day
    for d in drivers:
        day = simulate_day(d, days[d.id], T, orders, cfg, start=start.get(d.id))
        cost[d.id] = (day.late, day.drive)
    ctx = (T, orders, cfg, start)

    passes, changed = 0, True
    while changed and passes < cfg.max_passes:
        passes += 1
        changed = two_opt(drivers, days, cost, ctx)
        changed = relocate(drivers, days, cost, ctx) or changed
        changed = reinsert(no_room, drivers, days, cost, ctx) or changed
    log.info("improve: %d passes", passes)
    return days, no_room


def two_opt(drivers, days, cost, ctx) -> bool:
    """Inside each run, reverse a stretch of stops if that makes the driver's day cheaper."""
    T, orders, cfg, start = ctx
    changed = False
    for d in drivers:
        for r in range(len(days[d.id])):
            size = len(days[d.id][r])
            for a in range(size - 1):
                for b in range(a + 1, size):
                    run = days[d.id][r]
                    flipped = run[:a] + run[a : b + 1][::-1] + run[b + 1 :]
                    candidate = days[d.id][:r] + [flipped] + days[d.id][r + 1 :]
                    day = simulate_day(d, candidate, T, orders, cfg, start=start.get(d.id))
                    if not day.violations and (day.late, day.drive) < cost[d.id]:
                        days[d.id], cost[d.id] = candidate, (day.late, day.drive)
                        changed = True
    return changed


def relocate(drivers, days, cost, ctx) -> bool:
    """Take each order out and put it back in its cheapest place, if the plan gets cheaper.

    The cheapest place is construction's own search: any position in any run of any driver,
    or a new last run. A run left empty is dropped.
    """
    T, orders, cfg, start = ctx
    changed = False
    placed = [i for runs in days.values() for run in runs for i in run]
    for i in sorted(placed, key=lambda i: orders[i].id):
        owner = next(d for d in drivers if any(i in run for run in days[d.id]))
        without = [[j for j in run if j != i] for run in days[owner.id]]
        without = [run for run in without if run]
        day = simulate_day(owner, without, T, orders, cfg, start=start.get(owner.id))
        if day.violations:  # OSRM legs aren't a metric, so even a removal can break a rule
            continue

        trial_days = days | {owner.id: without}
        trial_cost = cost | {owner.id: (day.late, day.drive)}
        best = best_insertion(i, drivers, trial_days, trial_cost, *ctx)
        if best is None:  # its old spot was a mid-day run of its own, now dropped
            continue
        _, to, trial_days[to], trial_cost[to] = best
        if _total(trial_cost) < _total(cost):
            days.update(trial_days)
            cost.update(trial_cost)
            changed = True
    return changed


def reinsert(no_room, drivers, days, cost, ctx) -> bool:
    """Retry every NO_ROOM_LEFT order: earlier moves may have freed space."""
    orders = ctx[1]
    changed = False
    for i in sorted(no_room, key=lambda i: orders[i].id):
        best = best_insertion(i, drivers, days, cost, *ctx)
        if best is not None:
            _, to, days[to], cost[to] = best
            no_room.remove(i)
            changed = True
    return changed


def _total(cost: dict[str, tuple[int, int]]) -> tuple[int, int]:
    return sum(c[0] for c in cost.values()), sum(c[1] for c in cost.values())
