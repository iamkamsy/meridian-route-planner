"""The OSRM client. The only code that talks to OSRM; the solver just receives the matrix."""

from collections.abc import Callable
from functools import partial
from typing import NamedTuple

import httpx
import numpy as np

from meridian.settings import get_settings

Points = list[tuple[float, float]]  # (lat, lng)


def matrix(points: Points, url: str) -> np.ndarray:
    """Drive times in whole minutes between every pair of (lat, lng) points.

    One /table call. Seconds are rounded up so ETAs err late, never early.
    """
    coords = ";".join(f"{lng},{lat}" for lat, lng in points)  # OSRM wants lng,lat
    # A 200-order table takes ~5 s with MLD, past httpx's 5 s default.
    resp = httpx.get(
        f"{url}/table/v1/driving/{coords}", params={"annotations": "duration"}, timeout=60
    )
    resp.raise_for_status()

    seconds = np.array(resp.json()["durations"], dtype=float)  # null (no route) becomes NaN
    if np.isnan(seconds).any():
        raise ValueError("OSRM found no road route between some points")
    return np.ceil(seconds / 60).astype(np.int32)


def route(points: Points, url: str) -> dict:
    """The road path through points in order, as a GeoJSON LineString for the map."""
    coords = ";".join(f"{lng},{lat}" for lat, lng in points)
    resp = httpx.get(
        f"{url}/route/v1/driving/{coords}",
        params={"overview": "full", "geometries": "geojson"},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["routes"][0]["geometry"]


class Travel(NamedTuple):
    matrix: Callable[[Points], np.ndarray]
    route: Callable[[Points], dict]


def get_travel() -> Travel:
    """FastAPI dependency: the real OSRM client. API tests override it with a fake."""
    url = get_settings().osrm_url
    return Travel(partial(matrix, url=url), partial(route, url=url))


def straight_line(points: Points) -> np.ndarray:
    """Haversine km x 1.3 detour at 40 km/h, in whole minutes rounded up.

    Never used by the planner: the tests use it as a matrix without OSRM, and
    scripts/calibrate.py measures how far it is from the real road times.
    """
    lat, lng = np.radians(np.array(points)).T
    a = (
        np.sin((lat[:, None] - lat) / 2) ** 2
        + np.cos(lat[:, None]) * np.cos(lat) * np.sin((lng[:, None] - lng) / 2) ** 2
    )
    km = 2 * 6371 * np.arcsin(np.sqrt(a))
    return np.ceil(km * 1.3 / 40 * 60).astype(np.int32)
