"""Shared test helpers: a hand matrix, model builders, a fake travel client, a rules checker."""

import numpy as np

from meridian.models import Driver, Order, PlanRequest, PlanResponse
from meridian.settings import PlanConfig

CFG = PlanConfig()

# The worked example from the design doc: pharmacy (0) and stops A-E (1-5), whole minutes.
# Only the legs the example drives matter; the rest are plausible fillers.
#            P   A   B   C   D   E
HAND_T = [
    [0, 12, 15, 10, 14, 20],  # P
    [11, 0, 9, 14, 16, 22],  # A
    [14, 8, 0, 13, 12, 18],  # B
    [10, 13, 12, 0, 7, 13],  # C
    [13, 15, 11, 6, 0, 11],  # D
    [15, 21, 17, 12, 10, 0],  # E
]


def make_order(id: str, **kw) -> Order:
    fields = {"lat": 29.76, "lng": -95.37, "size": 1, "refrigerated": False, "placed_at": 480}
    return Order(id=id, **(fields | kw))


def make_driver(id: str = "d1", **kw) -> Driver:
    return Driver(id=id, **({"shift_start": 480, "shift_end": 960, "capacity": 12} | kw))


def fake_travel(T):
    """A travel client that returns a fixed matrix, for requests of matching size."""

    def travel(points):
        assert len(points) == len(T)
        return np.array(T, dtype=np.int32)

    return travel


def straight_line(points) -> np.ndarray:
    """Test-only matrix from coordinates: haversine km x 1.3 at 40 km/h, whole minutes."""
    lat, lng = np.radians(np.array(points)).T
    a = (
        np.sin((lat[:, None] - lat) / 2) ** 2
        + np.cos(lat[:, None]) * np.cos(lat) * np.sin((lng[:, None] - lng) / 2) ** 2
    )
    km = 2 * 6371 * np.arcsin(np.sqrt(a))
    return np.ceil(km * 1.3 / 40 * 60).astype(np.int32)


def request_of(orders, drivers=None) -> PlanRequest:
    return PlanRequest(
        pharmacy={"lat": 29.76, "lng": -95.37}, drivers=drivers or [make_driver()], orders=orders
    )


def assert_hard_rules(request: PlanRequest, response: PlanResponse, cfg: PlanConfig = CFG):
    """The letter's rules, checked on the response alone (not by re-running simulate_day)."""
    drivers = {d.id: d for d in request.drivers}
    orders = {o.id: o for o in request.orders}
    fridge_max = cfg.fridge_limit - cfg.fridge_buffer
    last_return = {}

    for run in response.runs:
        d = drivers[run.driver_id]
        assert sum(orders[s.order_id].size for s in run.stops) <= d.capacity, "over capacity"
        assert d.shift_start <= run.departure and run.return_at <= d.shift_end, "outside shift"
        assert run.departure >= last_return.get(d.id, d.shift_start), "runs overlap"
        last_return[d.id] = run.return_at
        for s in run.stops:
            if orders[s.order_id].refrigerated:
                assert s.delivered_at - run.departure <= fridge_max, "fridge limit broken"

    placed = [s.order_id for r in response.runs for s in r.stops]
    placed += [u.order_id for u in response.unassigned]
    assert sorted(placed) == sorted(orders), "an order is missing or placed twice"
