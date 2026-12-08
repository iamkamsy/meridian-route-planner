"""Greedy construction: urgency-sorted cheapest insertion.

Each order goes to the position that raises (late, drive) the least, scored by simulating
the whole driver's day. A new run at the end of each day is always one of the candidates.
"""

from collections.abc import Iterator

from meridian.schedule import simulate_day

Day = list[list[int]]


def build(drivers, todo, T, orders, cfg, start) -> tuple[dict[str, Day], list[int]]:
    """drivers must be sorted by ID: ties go to the first candidate seen.

    start maps a driver ID to the minute they are free (replan); missing means shift start.
    """
    days: dict[str, Day] = {d.id: [] for d in drivers}
    cost = {d.id: (0, 0) for d in drivers}  # (late, drive) of each driver's current day
    no_room = []

    urgency = sorted(
        todo, key=lambda i: (not orders[i].refrigerated, orders[i].promised_by, orders[i].id)
    )
    for i in urgency:
        best = best_insertion(i, drivers, days, cost, T, orders, cfg, start)
        if best is None:
            no_room.append(i)
        else:
            _, driver_id, days[driver_id], cost[driver_id] = best

    return days, no_room


def best_insertion(i, drivers, days, cost, T, orders, cfg, start):
    """The cheapest allowed place for order i, or None if every candidate breaks a rule.

    Returns (added (late, drive), driver id, that driver's new day, its new (late, drive)).
    """
    best = None
    for d in drivers:
        for runs in insertions(days[d.id], i):
            day = simulate_day(d, runs, T, orders, cfg, start=start.get(d.id))
            if day.violations:
                continue
            added = (day.late - cost[d.id][0], day.drive - cost[d.id][1])
            if best is None or added < best[0]:  # strict: earlier candidate wins ties
                best = (added, d.id, runs, (day.late, day.drive))
    return best


def insertions(runs: Day, i: int) -> Iterator[Day]:
    """Every day made by adding order i: each position of each run, then a new last run."""
    for r, run in enumerate(runs):
        for p in range(len(run) + 1):
            yield runs[:r] + [run[:p] + [i] + run[p:]] + runs[r + 1 :]
    yield runs + [[i]]
