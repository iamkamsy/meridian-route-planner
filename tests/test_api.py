"""The HTTP layer, with get_travel swapped for a straight-line matrix: no OSRM needed."""

import pytest
from fastapi.testclient import TestClient

from meridian.api import app
from meridian.travel import Travel, get_travel, straight_line


def fake_route(points):
    return {"type": "LineString", "coordinates": [[lng, lat] for lat, lng in points]}


app.dependency_overrides[get_travel] = lambda: Travel(straight_line, fake_route)
client = TestClient(app)


def at(hhmm, day="2026-11-24", offset="-06:00"):
    return f"{day}T{hhmm}:00{offset}"


EIGHT, NINE, TEN, FOUR_PM = at("08:00"), at("09:00"), at("10:00"), at("16:00")


def body(**changes):
    """A small valid /plan body in ISO times; changes replace top-level fields."""
    return {
        "pharmacy": {"lat": 29.7604, "lng": -95.3698},
        "drivers": [
            {"id": "d1", "shift_start": at("08:00"), "shift_end": at("16:00")},
            {"id": "d2", "shift_start": at("08:00"), "shift_end": at("16:00")},
        ],
        "orders": [
            {"id": "o1", "lat": 29.75, "lng": -95.36, "size": 1, "placed_at": at("08:10")},
            {"id": "o2", "lat": 29.78, "lng": -95.40, "size": 2, "placed_at": at("08:30")},
            {"id": "o3", "lat": 29.72, "lng": -95.33, "size": 1, "placed_at": at("09:00"),
             "refrigerated": True},
        ],
    } | changes  # fmt: skip


def order(id, placed_at=NINE, **kw):
    return {"id": id, "lat": 29.75, "lng": -95.36, "size": 1, "placed_at": placed_at} | kw


def driver(id, start=EIGHT, end=FOUR_PM):
    return {"id": id, "shift_start": start, "shift_end": end}


def post_plan(b, strategy="full"):
    return client.post(f"/api/plan?strategy={strategy}", json=b)


# --- Every 422 case in the design doc's Errors table, one test each ---


def test_duplicate_driver_ids():
    assert post_plan(body(drivers=[driver("d1"), driver("d1")])).status_code == 422


def test_duplicate_order_ids():
    assert post_plan(body(orders=[order("o1"), order("o1")])).status_code == 422


def test_latitude_out_of_range():
    assert post_plan(body(orders=[order("o1", lat=91)])).status_code == 422


def test_longitude_out_of_range():
    assert post_plan(body(orders=[order("o1", lng=-181)])).status_code == 422


def test_shift_end_before_shift_start():
    bad = driver("d1", start=at("16:00"), end=at("08:00"))
    assert post_plan(body(drivers=[bad])).status_code == 422


def test_promised_by_before_ready_at():
    bad = order("o1", ready_at=at("10:00"), promised_by=at("09:30"))
    assert post_plan(body(orders=[bad])).status_code == 422


def test_times_on_different_dates():
    bad = order("o1", placed_at=at("09:00", day="2026-11-25"))
    assert post_plan(body(orders=[bad])).status_code == 422


def test_time_without_an_offset():
    assert post_plan(body(orders=[order("o1", placed_at="2026-11-24T09:00:00")])).status_code == 422


def test_unknown_strategy():
    assert post_plan(body(), strategy="fastest").status_code == 422


def test_more_than_500_orders():
    orders = [order(f"o{k}") for k in range(501)]
    assert post_plan(body(orders=orders)).status_code == 422


def test_more_than_50_drivers():
    drivers = [driver(f"d{k}") for k in range(51)]
    assert post_plan(body(drivers=drivers)).status_code == 422


def replan_body(previous, now=TEN, **changes):
    return body(**changes) | {"now": now, "previous_plan": previous}


def test_previous_plan_naming_unknown_ids():
    previous = post_plan(body()).json()
    previous["runs"][0]["driver_id"] = "ghost"
    assert client.post("/api/replan", json=replan_body(previous)).status_code == 422


def test_new_order_placed_after_now():
    previous = post_plan(body()).json()
    late = order("o4", placed_at=at("10:30"))
    b = replan_body(previous, orders=body()["orders"] + [late])
    assert client.post("/api/replan", json=b).status_code == 422


# --- Shapes and round trips ---


@pytest.mark.parametrize("strategy", ["baseline", "greedy", "full"])
def test_plan_response_shape(strategy):
    r = post_plan(body(), strategy)
    assert r.status_code == 200
    plan = r.json()
    assert set(plan) == {"runs", "unassigned", "metrics"}
    placed = [s["order_id"] for run in plan["runs"] for s in run["stops"]]
    assert sorted(placed + [u["order_id"] for u in plan["unassigned"]]) == ["o1", "o2", "o3"]
    for run in plan["runs"]:
        assert run["geometry"]["type"] == "LineString"
        assert run["departure"].startswith("2026-11-24T")


def test_iso_round_trip_keeps_date_and_offset():
    times = {"day": "2026-03-05", "offset": "+01:00"}
    b = body(
        drivers=[driver("d1", at("08:00", **times), at("16:00", **times))],
        orders=[order("o1", placed_at=at("08:10", **times))],
    )
    run = post_plan(b).json()["runs"][0]
    # placed 8:10 + 10 prep = ready 8:20; loading 5 + 1 min: leaves 8:26 on the same day.
    assert run["departure"] == "2026-03-05T08:26:00+01:00"
    assert run["stops"][0]["eta"].endswith("+01:00")


def test_same_seed_gives_the_same_scenario():
    first = client.get("/api/scenario?size=10&seed=4").json()
    assert first == client.get("/api/scenario?size=10&seed=4").json()
    assert first != client.get("/api/scenario?size=10&seed=5").json()
    assert all(o["promised_by"] and o["ready_at"] for o in first["orders"])


def test_replan_over_http_works_on_a_plan_response():
    scenario = client.get("/api/scenario?size=50&seed=0").json()
    previous = post_plan(scenario).json()
    new = order("new", placed_at=at("11:00"))
    b = scenario | {
        "orders": scenario["orders"] + [new],
        "now": at("11:00"),
        "previous_plan": previous,
    }
    r = client.post("/api/replan", json=b)
    assert r.status_code == 200
    frozen = [run for run in previous["runs"] if run["departure"] <= at("11:00")]
    assert frozen and all(run in r.json()["runs"] for run in frozen)
    m = r.json()["metrics"]
    assert m["delivered"] + m["unassigned_count"] == 51
