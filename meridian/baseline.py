"""The letter's baseline: one order per trip, in arrival order, under the same rules."""

from meridian.schedule import simulate_day

Day = list[list[int]]


def build(drivers, todo, T, orders, cfg, start) -> tuple[dict[str, Day], list[int]]:
    """Each order becomes its own run for the driver who can leave soonest (ties: driver ID)."""
    days: dict[str, Day] = {d.id: [] for d in drivers}
    no_room = []

    for i in sorted(todo, key=lambda i: (orders[i].placed_at, orders[i].id)):
        best = None  # (departure, driver id)
        for d in drivers:
            day = simulate_day(d, days[d.id] + [[i]], T, orders, cfg, start=start.get(d.id))
            if not day.violations and (best is None or day.departures[-1] < best[0]):
                best = (day.departures[-1], d.id)

        if best is None:
            no_room.append(i)
        else:
            days[best[1]].append([i])

    return days, no_room
