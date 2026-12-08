"""Needs a running OSRM. Inside compose: docker compose run --rm app pytest -m integration.

From the host (OSRM_URL defaults to localhost:5000): uv run pytest -m integration.
"""

import numpy as np
import pytest

from meridian.settings import get_settings
from meridian.travel import matrix, route

pytestmark = pytest.mark.integration

OSRM_URL = get_settings().osrm_url
DOWNTOWN = (29.7604, -95.3698)
HOBBY_AIRPORT = (29.6454, -95.2789)  # ~16 km south-east of downtown


def test_matrix_is_square_and_complete():
    T = matrix([DOWNTOWN, HOBBY_AIRPORT, (29.7490, -95.4630)], OSRM_URL)
    assert T.shape == (3, 3)
    assert T.dtype == np.int32
    assert (np.diag(T) == 0).all()


def test_known_points_give_a_plausible_drive():
    # Swapped lat/lng would put both points in Antarctica: no route, or a wildly wrong time.
    T = matrix([DOWNTOWN, HOBBY_AIRPORT], OSRM_URL)
    assert 12 <= T[0][1] <= 40
    assert 12 <= T[1][0] <= 40


def test_route_follows_the_roads():
    path = route([DOWNTOWN, HOBBY_AIRPORT, DOWNTOWN], OSRM_URL)
    assert path["type"] == "LineString"
    assert len(path["coordinates"]) > 10  # real roads bend; a straight line would have 3 points
