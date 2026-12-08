"""improve.py's moves on hand-built days, with exact costs."""

import logging

from conftest import CFG, make_driver, make_order

from meridian.improve import improve
from meridian.schedule import simulate_day


def line_matrix(xs):
    """Points on a straight road: the pharmacy at x = 0, then one point per x, minutes apart."""
    xs = [0] + xs
    return [[abs(a - b) for b in xs] for a in xs]


def loose_orders(n):
    """n ordinary orders, all ready at 8:00 and promised by 15:00, so only drive matters."""
    return {i: make_order(f"o{i}", ready_at=480, promised_by=900) for i in range(1, n + 1)}


def drive(drivers, days, T, orders):
    return sum(simulate_day(d, days[d.id], T, orders, CFG).drive for d in drivers)


def test_two_opt_untangles_a_zig_zag_run():
    A, B, C, D = 1, 2, 3, 4  # 10, 20, 30 and 40 minutes down the road
    T, orders, drivers = line_matrix([10, 20, 30, 40]), loose_orders(4), [make_driver()]
    days = {"d1": [[A, C, B, D]]}  # out to 30, back to 20, out to 40: 100 min

    days, no_room = improve(days, [], drivers, T, orders, CFG, start={})

    assert days == {"d1": [[A, B, C, D]]}  # reversing the C, B stretch: straight out and back
    assert drive(drivers, days, T, orders) == 80
    assert no_room == []


def east_west():
    """d1 carries an east order on its west run; d2 is already going east."""
    W1, W2, E1, E2 = 1, 2, 3, 4
    T, orders = line_matrix([-20, -22, 20, 22]), loose_orders(4)
    return T, orders, {"d1": [[W1, W2, E1]], "d2": [[E2]]}


def test_relocate_moves_an_order_stuck_in_the_wrong_run(caplog):
    caplog.set_level(logging.INFO, logger="meridian.improve")
    T, orders, days = east_west()
    drivers = [make_driver("d1"), make_driver("d2")]
    assert drive(drivers, days, T, orders) == 84 + 44

    days, _ = improve(days, [], drivers, T, orders, CFG, start={})

    assert days == {"d1": [[1, 2]], "d2": [[3, 4]]}
    assert drive(drivers, days, T, orders) == 44 + 44  # 40 minutes saved
    assert "improve: 2 passes" in caplog.text  # pass 2 changes nothing, so the loop stops


def test_moves_that_break_a_hard_rule_are_refused():
    # Each move below would save 40 minutes, but breaks a rule:
    # - E1 to d2: d2 is back from its east run at 533; with E1 it would return at 537.
    # - E2 to d1's run: four orders on a 3-unit van.
    T, orders, days = east_west()
    drivers = [make_driver("d1", capacity=3), make_driver("d2", shift_end=535)]

    improved, _ = improve(days, [], drivers, T, orders, CFG, start={})

    assert improved == days


def test_a_quiet_first_pass_stops_the_loop(caplog):
    caplog.set_level(logging.INFO, logger="meridian.improve")
    T, orders, drivers = line_matrix([10, 20]), loose_orders(2), [make_driver()]

    days, _ = improve({"d1": [[1, 2]]}, [], drivers, T, orders, CFG, start={})

    assert days == {"d1": [[1, 2]]}
    assert "improve: 1 passes" in caplog.text


def test_reinsert_places_an_order_that_construction_left_out():
    T, orders, drivers = line_matrix([10, 20]), loose_orders(2), [make_driver()]

    days, no_room = improve({"d1": [[1]]}, [2], drivers, T, orders, CFG, start={})

    assert sorted(days["d1"][0]) == [1, 2]  # one run with both orders
    assert no_room == []
