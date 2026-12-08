"""replan.py: frozen runs stay put, everything else is re-planned around them."""

import pytest
from conftest import CFG, assert_hard_rules, make_order, straight_line
from pydantic import ValidationError

from meridian.models import ReplanRequest
from meridian.planner import plan
from meridian.replan import loading_began, replan
from meridian.scenario import generate

NOW = 600  # 10:00, mid-shift


def replan_at(now, seed, new_orders=(), offline=()):
    request = generate(50, 4, seed)
    previous = plan(request, "full", straight_line, CFG)
    body = request.model_dump() | {
        "orders": request.model_dump()["orders"] + [o.model_dump() for o in new_orders],
        "now": now,
        "previous_plan": previous,
        "offline": list(offline),
    }
    replan_request = ReplanRequest(**body)
    return replan_request, previous, replan(replan_request, straight_line, CFG)


@pytest.mark.parametrize("seed", range(5))
def test_departed_runs_come_back_unchanged(seed):
    _, previous, response = replan_at(NOW, seed)
    frozen = [r for r in previous.runs if r.departure <= NOW]
    assert frozen  # the test means nothing if no run has left yet
    kept = [r for r in response.runs if r.departure <= NOW]
    assert [r.model_dump_json() for r in kept] == [r.model_dump_json() for r in frozen]


@pytest.mark.parametrize("seed", range(5))
def test_new_runs_wait_for_now_and_for_the_driver(seed):
    _, previous, response = replan_at(NOW, seed)
    frozen = [r for r in previous.runs if r.departure <= NOW]
    for run in response.runs:
        if run in frozen:
            continue
        back = [r.return_at for r in frozen if r.driver_id == run.driver_id]
        assert run.departure > NOW
        assert run.departure >= max(back, default=0)  # not used before they're back


@pytest.mark.parametrize("seed", range(5))
def test_every_order_is_placed_or_reported(seed):
    new = [
        make_order("new1", placed_at=NOW),
        make_order("new2", placed_at=NOW, refrigerated=True, lat=29.80),
    ]
    request, _, response = replan_at(NOW, seed, new)
    assert_hard_rules(request, response)
    assert response.metrics.delivered + response.metrics.unassigned_count == 52


def test_replan_at_shift_start_equals_a_fresh_full_plan():
    request, previous, response = replan_at(480, seed=0)
    assert response == previous


@pytest.mark.parametrize("seed", range(5))
def test_an_offline_driver_finishes_their_run_and_gets_no_new_one(seed):
    request, previous, response = replan_at(NOW, seed, offline=["d02"])
    left = [r for r in previous.runs if r.driver_id == "d02" and r.departure <= NOW]
    theirs = [r for r in response.runs if r.driver_id == "d02"]
    assert any(r.driver_id == "d02" and r.departure > NOW for r in previous.runs)  # work to hand on
    assert [r.model_dump_json() for r in theirs] == [r.model_dump_json() for r in left]
    assert_hard_rules(request, response)
    assert response.metrics.delivered + response.metrics.unassigned_count == 50


def test_offline_must_name_known_drivers_and_leave_one_on_shift():
    with pytest.raises(ValidationError, match="unknown drivers: d99"):
        replan_at(NOW, 0, offline=["d99"])
    with pytest.raises(ValidationError, match="every driver is offline"):
        replan_at(NOW, 0, offline=["d01", "d02", "d03", "d04"])


def test_a_run_being_loaded_is_kept_even_with_a_new_order():
    request = generate(50, 4, 0)
    previous = plan(request, "full", straight_line, CFG)
    run = next(r for r in previous.runs if loading_began(r, CFG) > 540)
    now = loading_began(run, CFG) + 1  # loading has begun, the run hasn't left
    body = request.model_dump() | {
        "orders": request.model_dump()["orders"] + [make_order("new1", placed_at=now).model_dump()],
        "now": now,
        "previous_plan": previous,
    }
    response = replan(ReplanRequest(**body), straight_line, CFG)
    assert run.departure > now
    assert run in response.runs
