"""simulate.py: the replay is simulate_day with noise, and the noise is seeded."""

import numpy as np
from conftest import CFG, straight_line

from meridian.planner import plan, points
from meridian.scenario import generate
from meridian.simulate import replay

QUIET = {"sigma": 0, "service_sd": 0, "slow_share": 0}


def planned(seed=0):
    request = generate(50, 4, seed)
    T = straight_line(points(request))
    return request, plan(request, "full", lambda _: T, CFG), T


def test_without_noise_the_replay_is_the_plan():
    request, response, T = planned()
    stats = replay(request, response, T, CFG, n=3, **QUIET)

    lates = [s.late_min for run in response.runs for s in run.stops]
    assert stats.expected_late == response.metrics.late_count
    assert stats.p95_worst_late == max(lates)
    assert stats.fridge_breach_rate == 0  # the plan keeps a 10-minute buffer under the limit


def test_same_seed_gives_the_same_statistics():
    request, response, T = planned()
    first = replay(request, response, T, CFG, n=50, seed=7)
    assert first == replay(request, response, T, CFG, n=50, seed=7)
    assert first != replay(request, response, T, CFG, n=50, seed=8)


def test_noise_makes_things_worse_not_better():
    request, response, T = planned()
    stats = replay(request, response, T, CFG, n=100)
    assert stats.expected_late >= response.metrics.late_count
    assert np.isfinite(stats.p95_worst_late)
