"""Needs a running OSRM: docker compose up -d osrm, then uv run pytest -m integration."""

import numpy as np
import pytest

from meridian.travel import matrix

pytestmark = pytest.mark.integration

OSRM_URL = "http://localhost:5000"  # host run; the app container moves in with the API phase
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
