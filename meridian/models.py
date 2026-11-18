"""Request and response models.

Times are integer minutes since midnight (540 = 9:00). ISO-8601 conversion and the 422
validators are added at the API edge later; the solver only ever sees these integers.
"""

from typing import Literal

from pydantic import BaseModel

Reason = Literal[
    "EXCEEDS_ALL_CAPACITY",
    "REFRIGERATED_UNREACHABLE",
    "NO_SHIFT_FITS",
    "NO_ROOM_LEFT",
]


class Pharmacy(BaseModel):
    lat: float
    lng: float


class Driver(BaseModel):
    id: str
    shift_start: int
    shift_end: int
    capacity: int = 12


class Order(BaseModel):
    id: str
    lat: float
    lng: float
    size: Literal[1, 2, 3]
    refrigerated: bool = False
    placed_at: int
    ready_at: int | None = None  # planner fills: placed_at + prep
    promised_by: int | None = None  # planner fills: the promise formula


class PlanRequest(BaseModel):
    pharmacy: Pharmacy
    drivers: list[Driver]
    orders: list[Order]


class Stop(BaseModel):
    order_id: str
    eta: int  # arrival
    delivered_at: int  # arrival + service
    late_min: int


class Run(BaseModel):
    driver_id: str
    run_no: int
    departure: int
    return_at: int
    stops: list[Stop]


class Unassigned(BaseModel):
    order_id: str
    reason: Reason


class Metrics(BaseModel):
    total_drive_min: int
    late_count: int
    avg_delivery_min: float
    unassigned_count: int
    delivered: int
    drive_per_delivery: float


class PlanResponse(BaseModel):
    runs: list[Run]
    unassigned: list[Unassigned]
    metrics: Metrics
