"""The OSRM client. The only code that talks to OSRM; the solver just receives the matrix."""

import httpx
import numpy as np


def matrix(points: list[tuple[float, float]], url: str) -> np.ndarray:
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
