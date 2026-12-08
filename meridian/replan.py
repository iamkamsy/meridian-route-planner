"""Re-plan mid-day: keep the runs that already left, plan everything else with full.

The only link between the frozen runs and the new plan is each driver's start time:
a driver who is out on a run is free again when they get back.
"""

from meridian.models import PlanResponse, ReplanRequest
from meridian.planner import Travel, fill_defaults, points, solve, to_runs
from meridian.schedule import metrics as compute_metrics
from meridian.schedule import simulate_day
from meridian.settings import PlanConfig


def replan(request: ReplanRequest, travel: Travel, cfg: PlanConfig) -> PlanResponse:
    now = request.now
    frozen = [r for r in request.previous_plan.runs if r.departure <= now]
    on_the_road = {s.order_id for r in frozen for s in r.stops}

    drivers = sorted(request.drivers, key=lambda d: d.id)
    start = {
        d.id: max([now, d.shift_start] + [r.return_at for r in frozen if r.driver_id == d.id])
        for d in drivers
    }

    # One matrix for the whole day: frozen orders are needed for the whole-day metrics.
    T = travel(points(request)).tolist()
    orders = fill_defaults(request, T, cfg)
    pool = [i for i, o in orders.items() if o.id not in on_the_road]
    days, results, unassigned = solve(drivers, orders, pool, "full", T, cfg, start)
    fresh = to_runs(drivers, days, results, orders)

    # Frozen runs go back unchanged. Each new run is numbered after its driver's frozen ones.
    runs = []
    for d in drivers:
        kept = [r for r in frozen if r.driver_id == d.id]
        new = [r for r in fresh if r.driver_id == d.id]
        runs += kept + [r.model_copy(update={"run_no": len(kept) + r.run_no}) for r in new]

    # Re-simulating a frozen run from the moment its loading began reproduces its times,
    # so the metrics count every delivery of the day through simulate_day.
    index = {o.id: i for i, o in orders.items()}
    by_id = {d.id: d for d in drivers}
    for r in frozen:
        run = [index[s.order_id] for s in r.stops]
        loading_began = r.departure - cfg.load_run - cfg.load_order * len(run)
        results.append(simulate_day(by_id[r.driver_id], [run], T, orders, cfg, start=loading_began))

    return PlanResponse(
        runs=runs,
        unassigned=unassigned,
        metrics=compute_metrics(results, orders, len(unassigned)),
    )
