"""The HTTP layer. Handlers only parse, call the planner or replan, add road paths, return."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from meridian.models import PlanRequest, PlanResponse, ReplanRequest
from meridian.planner import Strategy, fill_defaults, plan, points
from meridian.replan import replan
from meridian.scenario import default_drivers, generate
from meridian.settings import get_settings
from meridian.travel import Travel, get_travel

DEMO_DAY = datetime(2026, 11, 24, tzinfo=timezone(timedelta(hours=-6)))  # Houston, CST
FRONTEND = Path(__file__).parent.parent / "frontend" / "dist"

app = FastAPI(title="Meridian Route Planner")
TravelDep = Annotated[Travel, Depends(get_travel)]


@app.get("/api/scenario", response_model=PlanRequest)
def scenario(
    travel: TravelDep,
    size: Annotated[int, Query(ge=1, le=500)] = 50,
    seed: int = 0,
    drivers: Annotated[int | None, Query(ge=1, le=50)] = None,
):
    """A seeded synthetic day, with every order's ready_at and promised_by filled in."""
    request = generate(size, drivers or default_drivers(size), seed)
    T = travel.matrix(points(request)).tolist()
    request.orders = list(fill_defaults(request, T, get_settings().plan_config()).values())
    return _json(request, DEMO_DAY)


@app.post("/api/plan", response_model=PlanResponse)
def plan_day(request: PlanRequest, travel: TravelDep, strategy: Strategy = "full"):
    response = plan(request, strategy, travel.matrix, get_settings().plan_config())
    return _with_roads(response, request, travel)


@app.post("/api/replan", response_model=PlanResponse)
def replan_day(request: ReplanRequest, travel: TravelDep):
    """Keep the runs that left by now, re-plan the rest with the full strategy."""
    response = replan(request, travel.matrix, get_settings().plan_config())
    return _with_roads(response, request, travel)


def _with_roads(response: PlanResponse, request: PlanRequest, travel: Travel) -> JSONResponse:
    """Add each run's road path (pharmacy, stops, pharmacy), then answer in ISO times."""
    home = (request.pharmacy.lat, request.pharmacy.lng)
    where = {o.id: (o.lat, o.lng) for o in request.orders}
    for run in response.runs:
        if run.geometry is None:  # frozen runs on replan keep the path they came with
            run.geometry = travel.route([home] + [where[s.order_id] for s in run.stops] + [home])
    return _json(response, request._origin)


def _json(model: BaseModel, origin: datetime | None) -> JSONResponse:
    """Serialize with times on the request's date and offset (plain minutes if it had none)."""
    return JSONResponse(model.model_dump(mode="json", context={"origin": origin}))


if FRONTEND.is_dir():  # after the /api routes, so they win
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
