"""Rolling evaluation: what does knowing the whole day up front buy?

/plan sees every order at 08:00. A real pharmacy learns about each order when it is placed.
This replays each scenario in time order: at every placed_at, replan() gets the orders
placed so far, the plan so far and now = that minute. Runs that left are frozen, so the
day ends as a dispatcher would have lived it. The last replan's metrics cover the whole
day and sit beside the offline full plan on the same scenario.

Writes eval/results/rolling.md. Run: uv run python -m eval.rolling   (needs OSRM, or the cache)
"""

import logging
import time

import numpy as np

from eval.evaluate import METRICS, RESULTS, SEEDS, SIZES, mean_sd, scenario
from meridian.models import Metrics, PlanResponse, ReplanRequest
from meridian.planner import plan
from meridian.replan import replan
from meridian.scenario import default_drivers
from meridian.settings import PlanConfig

EMPTY = PlanResponse(
    runs=[],
    unassigned=[],
    metrics=Metrics(
        total_drive_min=0, late_count=0, avg_delivery_min=0, unassigned_count=0,
        delivered=0, drive_per_delivery=0,
    ),
)  # fmt: skip


def rolling(request, T, cfg) -> PlanResponse:
    """Replan at every distinct placed_at with only the orders placed by then."""
    T = np.asarray(T)
    current = EMPTY
    for now in sorted({o.placed_at for o in request.orders}):
        known = [k for k, o in enumerate(request.orders) if o.placed_at <= now]
        idx = [0] + [k + 1 for k in known]  # matrix index 0 is the pharmacy
        body = request.model_dump() | {
            "orders": [request.orders[k].model_dump() for k in known],
            "now": now,
            "previous_plan": current,
        }
        current = replan(ReplanRequest(**body), lambda _, i=idx: T[np.ix_(i, i)], cfg)
    return current


def summary(response: PlanResponse) -> dict:
    """The metrics plus late minutes, the number the planner actually minimizes."""
    late_min = sum(s.late_min for r in response.runs for s in r.stops)
    return response.metrics.model_dump() | {"late_min": late_min}


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cfg = PlanConfig()

    rows = {}  # (size, mode) -> list of Metrics dicts
    for n in SIZES:
        for seed in SEEDS:
            request, T = scenario(n, seed)
            offline = plan(request, "full", lambda _, T=T: T, cfg)
            began = time.perf_counter()
            live = rolling(request, T, cfg)
            seconds = time.perf_counter() - began
            for mode, response in [("offline", offline), ("rolling", live)]:
                rows.setdefault((n, mode), []).append(summary(response))
            logging.info(
                "%d orders, seed %d: late min %d offline vs %d rolling, drive %d vs %d (%.0f s)",
                n, seed, summary(offline)["late_min"], summary(live)["late_min"],
                offline.metrics.total_drive_min, live.metrics.total_drive_min, seconds,
            )  # fmt: skip

    columns = METRICS[:3] + [("late_min", "Late minutes")] + METRICS[3:]
    header = ["Orders", "Drivers", "Planning"] + [label for _, label in columns]
    lines = [
        f"Full strategy, mean ± SD over {len(SEEDS)} seeds, real OSRM road times.",
        "offline: one /plan that sees the whole day at 08:00.",
        "rolling: a replan at every order's placed_at, seeing only the orders placed so far.",
        "",
        "| " + " | ".join(header) + " |",
        "|" + " --- |" * len(header),
    ]
    for n in SIZES:
        for mode in ["offline", "rolling"]:
            cells = [mean_sd([r[key] for r in rows[(n, mode)]]) for key, _ in columns]
            lines.append(f"| {n} | {default_drivers(n)} | {mode} | " + " | ".join(cells) + " |")
    (RESULTS / "rolling.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
