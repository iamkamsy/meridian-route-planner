"""replan.py: frozen runs stay put, everything else is re-planned around them."""

import pytest
from conftest import CFG, assert_hard_rules, make_order, straight_line

from meridian.models import ReplanRequest
from meridian.planner import plan
from meridian.replan import replan
from meridian.scenario import generate

NOW = 600  # 10:00, mid-shift


def replan_at(now, seed, new_orders=()):
    request = generate(50, 4, seed)
    previous = plan(request, "full", straight_line, CFG)
    body = request.model_dump() | {
        "orders": request.model_dump()["orders"] + [o.model_dump() for o in new_orders],
        "now": now,
        "previous_plan": previous,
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
