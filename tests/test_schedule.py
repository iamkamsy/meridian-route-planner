"""simulate_day on hand-traced days, with exact minute values."""

from conftest import CFG, HAND_T, make_driver, make_order

from meridian.schedule import StopTime, metrics, plan_cost, simulate_day

A, B, C, D, E = 1, 2, 3, 4, 5


def worked_example_orders():
    """The doc's driver's-day diagram: run 1 = A (fridge), B; run 2 = C, D, E."""
    return {
        A: make_order("A", refrigerated=True, placed_at=480, ready_at=490, promised_by=560),
        B: make_order("B", placed_at=490, ready_at=500, promised_by=560),
        C: make_order("C", placed_at=500, ready_at=510, promised_by=600),
        D: make_order("D", placed_at=510, ready_at=520, promised_by=600),
        E: make_order("E", placed_at=520, ready_at=530, promised_by=590),
    }


def test_worked_example_minute_for_minute():
    day = simulate_day(make_driver(), [[A, B], [C, D, E]], HAND_T, worked_example_orders(), CFG)

    # Run 1 waits for B (ready 8:20), loads 5 + 2, leaves 8:27; back 9:08.
    # Run 2 loads 5 + 3 from 9:08, leaves 9:16; E is handed over 3 min after its 9:50 promise.
    assert day.departures == [507, 556]
    assert day.returns == [548, 608]
    assert day.stops == [
        StopTime(A, 519, 522, 0),  # fridge clock: 522 - 507 = 15 of 50
        StopTime(B, 531, 534, 0),
        StopTime(C, 566, 569, 0),
        StopTime(D, 576, 579, 0),
        StopTime(E, 590, 593, 3),
    ]
    assert day.late == 3
    assert day.drive == (12 + 9 + 14) + (10 + 7 + 11 + 15)
    assert day.violations == []


def test_worked_example_metrics():
    orders = worked_example_orders()
    day = simulate_day(make_driver(), [[A, B], [C, D, E]], HAND_T, orders, CFG)
    m = metrics([day], orders, unassigned=0)

    assert m.total_drive_min == 78
    assert m.late_count == 1
    assert m.delivered == 5
    assert m.avg_delivery_min == (42 + 44 + 69 + 69 + 73) / 5
    assert m.drive_per_delivery == 15.6
    assert plan_cost([day], unassigned=2) == (2, 3, 78)


def test_departure_waits_for_latest_ready_at():
    orders = {1: make_order("x", ready_at=600, promised_by=900)}
    T = [[0, 10], [10, 0]]

    day = simulate_day(make_driver(), [[1]], T, orders, CFG)
    assert day.departures == [600 + 5 + 1]

    # A driver who is busy until 700 leaves after loading from then instead.
    day = simulate_day(make_driver(), [[1]], T, orders, CFG, start=700)
    assert day.departures == [700 + 5 + 1]


def fridge_day(minutes_to_customer):
    orders = {1: make_order("f", refrigerated=True, ready_at=480, promised_by=900)}
    T = [[0, minutes_to_customer], [minutes_to_customer, 0]]
    return simulate_day(make_driver(), [[1]], T, orders, CFG)


def test_fridge_stop_at_exactly_50_minutes_passes():
    assert fridge_day(47).violations == []  # 47 drive + 3 handoff = 60 - 10 buffer


def test_fridge_stop_at_51_minutes_fails():
    assert fridge_day(48).violations == [("FRIDGE", 1)]


def test_shift_end_violation_is_reported():
    orders = {1: make_order("x", ready_at=480, promised_by=900)}
    T = [[0, 30], [30, 0]]
    # Leaves 486, delivers 516 + 3, back at 549: one minute past a 548 shift end.
    day = simulate_day(make_driver(shift_end=548), [[1]], T, orders, CFG)
    assert day.returns == [549]
    assert day.violations == [("SHIFT_END", (1,))]


def test_capacity_violation_is_reported():
    orders = {i: make_order(f"o{i}", size=3, ready_at=480, promised_by=900) for i in (1, 2)}
    T = [[0, 5, 5], [5, 0, 5], [5, 5, 0]]
    day = simulate_day(make_driver(capacity=5), [[1, 2]], T, orders, CFG)
    assert day.violations == [("CAPACITY", (1, 2))]


def test_late_minutes_add_up_across_stops():
    orders = {
        1: make_order("a", ready_at=480, promised_by=490),
        2: make_order("b", ready_at=480, promised_by=500),
    }
    T = [[0, 10, 20], [10, 0, 10], [20, 10, 0]]
    # Leaves 487: a delivered 500 (10 late), b delivered 513 (13 late).
    day = simulate_day(make_driver(), [[1, 2]], T, orders, CFG)
    assert [s.late for s in day.stops] == [10, 13]
    assert day.late == 23
