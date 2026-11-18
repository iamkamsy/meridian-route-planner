"""The baseline: one stop per run, arrival order, soonest driver, same hard rules."""

import pytest
from conftest import (
    CFG,
    assert_hard_rules,
    fake_travel,
    make_driver,
    make_order,
    request_of,
    straight_line,
)

from meridian.planner import plan
from meridian.scenario import generate

T3 = [[0, 10, 10, 10], [10, 0, 5, 5], [10, 5, 0, 5], [10, 5, 5, 0]]


@pytest.mark.parametrize("seed", range(5))
def test_one_stop_per_run_under_the_same_rules(seed):
    request = generate(50, 4, seed)
    response = plan(request, "baseline", straight_line, CFG)
    assert all(len(run.stops) == 1 for run in response.runs)
    assert_hard_rules(request, response)


def test_orders_are_taken_in_placed_at_order():
    # IDs run opposite to arrival, so ID order would give the reverse.
    orders = [
        make_order("o1", placed_at=520),
        make_order("o2", placed_at=500),
        make_order("o3", placed_at=480),
    ]
    response = plan(request_of(orders), "baseline", fake_travel(T3), CFG)
    assert [run.stops[0].order_id for run in response.runs] == ["o3", "o2", "o1"]


def test_each_order_goes_to_the_driver_who_can_leave_soonest():
    orders = [make_order(f"o{k}", placed_at=480) for k in (1, 2, 3)]
    drivers = [make_driver("d2"), make_driver("d1")]
    response = plan(request_of(orders, drivers), "baseline", fake_travel(T3), CFG)

    # o1: both free, tie goes to d1. o2: d2 is free sooner. o3: d1 is back first.
    assignment = {run.stops[0].order_id: run.driver_id for run in response.runs}
    assert assignment == {"o1": "d1", "o2": "d2", "o3": "d1"}
