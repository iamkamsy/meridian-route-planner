"""The letter's three required tests, plus reason codes and determinism."""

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

SIZES = [(10, 2), (50, 4)]  # (orders, drivers), as in the doc's scenarios


@pytest.mark.parametrize("strategy", ["greedy", "full"])
@pytest.mark.parametrize("n_orders,n_drivers", SIZES)
@pytest.mark.parametrize("seed", range(20))
def test_capacity_fridge_and_exactly_once(seed, n_orders, n_drivers, strategy):
    request = generate(n_orders, n_drivers, seed)
    response = plan(request, strategy, straight_line, CFG)
    assert_hard_rules(request, response)


def cost(response):
    """The objective tuple, read off the response: (unassigned, late minutes, drive)."""
    late = sum(s.late_min for run in response.runs for s in run.stops)
    return response.metrics.unassigned_count, late, response.metrics.total_drive_min


@pytest.mark.parametrize("n_orders,n_drivers", SIZES)
@pytest.mark.parametrize("seed", range(20))
def test_full_never_scores_worse_than_greedy(seed, n_orders, n_drivers):
    request = generate(n_orders, n_drivers, seed)
    full = plan(request, "full", straight_line, CFG)
    greedy = plan(request, "greedy", straight_line, CFG)
    assert cost(full) <= cost(greedy)


def reasons(response):
    return {u.order_id: u.reason for u in response.unassigned}


@pytest.mark.parametrize("strategy", ["baseline", "greedy", "full"])
def test_order_larger_than_every_vehicle(strategy):
    request = request_of([make_order("big", size=3)], [make_driver(capacity=2)])
    response = plan(request, strategy, fake_travel([[0, 10], [10, 0]]), CFG)
    assert reasons(response) == {"big": "EXCEEDS_ALL_CAPACITY"}


@pytest.mark.parametrize("strategy", ["baseline", "greedy", "full"])
def test_fridge_order_too_far_even_alone(strategy):
    request = request_of([make_order("far", refrigerated=True)])
    response = plan(request, strategy, fake_travel([[0, 48], [48, 0]]), CFG)  # 48 + 3 > 50
    assert reasons(response) == {"far": "REFRIGERATED_UNREACHABLE"}


@pytest.mark.parametrize("strategy", ["baseline", "greedy", "full"])
def test_order_placed_too_late_for_any_shift(strategy):
    request = request_of([make_order("late", placed_at=930)])  # ready 940, back after 960
    response = plan(request, strategy, fake_travel([[0, 10], [10, 0]]), CFG)
    assert reasons(response) == {"late": "NO_SHIFT_FITS"}


@pytest.mark.parametrize("strategy", ["baseline", "greedy", "full"])
def test_second_order_finds_the_day_full(strategy):
    # Each order fits alone (back 529), but no 80-minute shift fits both,
    # whether as two runs (back 578) or one run (back 563).
    orders = [make_order("o1", placed_at=470), make_order("o2", placed_at=470)]
    T = [[0, 20, 20], [20, 0, 30], [20, 30, 0]]
    request = request_of(orders, [make_driver(shift_end=560)])
    response = plan(request, strategy, fake_travel(T), CFG)
    assert reasons(response) == {"o2": "NO_ROOM_LEFT"}
    assert_hard_rules(request, response)


@pytest.mark.parametrize("strategy", ["greedy", "full"])
def test_same_input_gives_the_same_plan(strategy):
    request = generate(50, 4, seed=3)
    assert plan(request, strategy, straight_line, CFG) == plan(
        request, strategy, straight_line, CFG
    )
