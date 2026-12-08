"""Seeded synthetic scenarios: a made-up central Houston pharmacy and clustered customers.

All randomness in the project lives here, behind an explicit seed.
"""

import numpy as np

from meridian.models import Driver, Order, Pharmacy, PlanRequest

PHARMACY = Pharmacy(lat=29.7604, lng=-95.3698)  # downtown Houston
KM_PER_DEG_LAT = 111.0
KM_PER_DEG_LNG = 111.0 * np.cos(np.radians(PHARMACY.lat))
RADIUS_KM = 12.0
DAY_START, LAST_ORDER, DAY_END = 8 * 60, 14 * 60, 16 * 60


def default_drivers(n_orders: int) -> int:
    """About 25 orders per driver, at least 2: gives the doc's 2/4/8 for 10/50/200 orders."""
    return {10: 2, 50: 4, 200: 8}.get(n_orders, max(2, n_orders // 25))


def generate(n_orders: int, n_drivers: int, seed: int) -> PlanRequest:
    rng = np.random.default_rng(seed)

    # 3-5 cluster centres, then customers spread ~1.5 km around them, all within 12 km.
    centres = [_random_point_in_disc(rng, RADIUS_KM * 0.8) for _ in range(rng.integers(3, 6))]
    orders = []
    for k in range(n_orders):
        cx, cy = centres[rng.integers(len(centres))]
        x, y = rng.normal(cx, 1.5), rng.normal(cy, 1.5)
        x, y = _clip_to_disc(x, y, RADIUS_KM)
        orders.append(
            Order(
                id=f"o{k + 1:03d}",
                lat=round(PHARMACY.lat + y / KM_PER_DEG_LAT, 6),
                lng=round(PHARMACY.lng + x / KM_PER_DEG_LNG, 6),
                size=int(rng.choice([1, 2, 3], p=[0.6, 0.3, 0.1])),
                refrigerated=bool(rng.random() < 0.15),
                placed_at=int(rng.integers(DAY_START, LAST_ORDER + 1)),
            )
        )

    drivers = [
        Driver(id=f"d{k + 1:02d}", shift_start=DAY_START, shift_end=DAY_END)
        for k in range(n_drivers)
    ]
    return PlanRequest(pharmacy=PHARMACY, drivers=drivers, orders=orders)


def _random_point_in_disc(rng: np.random.Generator, radius: float) -> tuple[float, float]:
    r = radius * np.sqrt(rng.random())  # sqrt keeps the density uniform over the area
    theta = rng.random() * 2 * np.pi
    return r * np.cos(theta), r * np.sin(theta)


def _clip_to_disc(x: float, y: float, radius: float) -> tuple[float, float]:
    r = np.hypot(x, y)
    return (x, y) if r <= radius else (x * radius / r, y * radius / r)
