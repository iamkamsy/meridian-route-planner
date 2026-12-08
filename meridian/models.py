"""Request and response models: the trust boundary.

Inside the solver every time is an integer number of minutes since midnight (540 = 9:00).
On the wire, times are ISO-8601 with a UTC offset. A request's times are parsed to minutes
since midnight of its date, and that midnight is kept so the response can be written back
with the same date and offset (pass it as {"origin": ...} serialization context).
Plain integers are accepted too, which keeps the tests and the evaluation free of dates.

Every 422 rule lives here, so the solver can assume valid input.
"""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    Field,
    PlainSerializer,
    PrivateAttr,
    SerializationInfo,
    WithJsonSchema,
    model_validator,
)

Reason = Literal[
    "EXCEEDS_ALL_CAPACITY",
    "REFRIGERATED_UNREACHABLE",
    "NO_SHIFT_FITS",
    "NO_ROOM_LEFT",
]

TIME_FIELDS = {
    "shift_start", "shift_end", "placed_at", "ready_at", "promised_by",
    "now", "departure", "return_at", "eta", "delivered_at",
}  # fmt: skip


def _to_iso(minutes: int, info: SerializationInfo) -> int | str:
    origin = (info.context or {}).get("origin")
    return minutes if origin is None else (origin + timedelta(minutes=minutes)).isoformat()


Minutes = Annotated[
    int,
    PlainSerializer(_to_iso),
    WithJsonSchema({"type": "string", "format": "date-time"}),
]
Lat = Annotated[float, Field(ge=-90, le=90)]
Lng = Annotated[float, Field(ge=-180, le=180)]


def parse_times(data: dict) -> tuple[dict, datetime | None]:
    """Copy of data with every ISO time turned into minutes, and the midnight they count from.

    The first time sets the date and offset. Later times are read in that offset and must
    fall on the same date.
    """
    origin = None

    def minutes(text: str) -> int:
        nonlocal origin
        t = datetime.fromisoformat(text)
        if t.tzinfo is None:
            raise ValueError(f"{text} has no UTC offset, e.g. 2026-11-24T09:15:00-06:00")
        if origin is None:
            origin = t.replace(hour=0, minute=0, second=0, microsecond=0)
        t = t.astimezone(origin.tzinfo)
        if t.date() != origin.date():
            raise ValueError(f"{text} is not on {origin.date()}: one request covers one day")
        return t.hour * 60 + t.minute

    def walk(x):
        if isinstance(x, dict):
            return {
                k: minutes(v) if k in TIME_FIELDS and isinstance(v, str) else walk(v)
                for k, v in x.items()
            }
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x

    return walk(data), origin


def _duplicates(ids: list[str]) -> list[str]:
    return sorted({i for i in ids if ids.count(i) > 1})


class Pharmacy(BaseModel):
    lat: Lat
    lng: Lng


class Driver(BaseModel):
    id: str
    shift_start: Minutes
    shift_end: Minutes
    capacity: int = 12

    @model_validator(mode="after")
    def _shift_ends_after_it_starts(self):
        if self.shift_end <= self.shift_start:
            raise ValueError(f"driver {self.id}: shift_end must be after shift_start")
        return self


class Order(BaseModel):
    id: str
    lat: Lat
    lng: Lng
    size: Literal[1, 2, 3]
    refrigerated: bool = False
    placed_at: Minutes
    ready_at: Minutes | None = None  # planner fills: placed_at + prep
    promised_by: Minutes | None = None  # planner fills: the promise formula

    @model_validator(mode="after")
    def _promise_after_ready(self):
        if None not in (self.ready_at, self.promised_by) and self.promised_by < self.ready_at:
            raise ValueError(f"order {self.id}: promised_by is before ready_at")
        return self


class PlanRequest(BaseModel):
    pharmacy: Pharmacy
    drivers: list[Driver] = Field(max_length=50)
    orders: list[Order] = Field(max_length=500)
    _origin: datetime | None = PrivateAttr(default=None)  # midnight of the request's date

    @model_validator(mode="wrap")
    @classmethod
    def _iso_to_minutes(cls, data, handler):
        origin = None
        if isinstance(data, dict):
            data, origin = parse_times(data)
        request = handler(data)
        if origin is not None:
            request._origin = origin
        return request

    @model_validator(mode="after")
    def _unique_ids(self):
        for kind, items in (("driver", self.drivers), ("order", self.orders)):
            if dup := _duplicates([x.id for x in items]):
                raise ValueError(f"duplicate {kind} IDs: {', '.join(dup)}")
        return self


class Stop(BaseModel):
    order_id: str
    eta: Minutes  # arrival
    delivered_at: Minutes  # arrival + service
    late_min: int


class Run(BaseModel):
    driver_id: str
    run_no: int
    departure: Minutes
    return_at: Minutes
    stops: list[Stop]
    geometry: dict | None = None  # GeoJSON LineString on real roads, added by the API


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


class ReplanRequest(PlanRequest):
    """The day's full order list (original + new), the current time and the plan so far.

    offline names drivers who stop at now: a run they are out on is finished, they take no new one.
    """

    now: Minutes
    previous_plan: PlanResponse
    offline: list[str] = []

    @model_validator(mode="after")
    def _consistent_with_previous_plan(self):
        drivers = {d.id for d in self.drivers}
        orders = {o.id for o in self.orders}
        planned = {s.order_id for r in self.previous_plan.runs for s in r.stops}
        planned |= {u.order_id for u in self.previous_plan.unassigned}

        unknown = ({r.driver_id for r in self.previous_plan.runs} - drivers) | (planned - orders)
        if unknown:
            raise ValueError(f"previous_plan names unknown IDs: {', '.join(sorted(unknown))}")

        if strangers := sorted(set(self.offline) - drivers):
            raise ValueError(f"offline names unknown drivers: {', '.join(strangers)}")
        if drivers <= set(self.offline):
            raise ValueError("every driver is offline: at least one must stay on shift")

        early = [o.id for o in self.orders if o.id not in planned and o.placed_at > self.now]
        if early:
            raise ValueError(f"new orders placed after now: {', '.join(early)}")
        return self
