"""The evaluation: sizes x seeds x strategies on real OSRM road times.

Writes to eval/results/: results.csv (one row per run), results.md (mean ± SD per size and
strategy), metrics.png and fairness.png (bar charts) and runtime.png. It calls the planner
in Python, never over HTTP. Each scenario's matrix comes from OSRM once and is cached under
eval/.cache/, so re-runs only cost the solving.

Run: uv run python -m eval.evaluate   (needs OSRM: docker compose up -d osrm)
"""

import csv
import logging
import statistics
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # files only, no window
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from meridian.planner import plan, points  # noqa: E402
from meridian.scenario import default_drivers, generate  # noqa: E402
from meridian.settings import PlanConfig, get_settings  # noqa: E402
from meridian.travel import matrix  # noqa: E402

RESULTS = Path(__file__).parent / "results"
CACHE = Path(__file__).parent / ".cache"
SIZES = [10, 50, 200]
SEEDS = range(5)
STRATEGIES = ["baseline", "greedy", "full"]
RUNTIME_SIZES = [10, 25, 50, 100, 200, 300]  # 400 took over a minute: the doc's rule

# (CSV column, label). Delivered comes first so it sits beside every other number.
METRICS = [
    ("delivered", "Delivered"),
    ("total_drive_min", "Total drive (min)"),
    ("late_count", "Late deliveries"),
    ("avg_delivery_min", "Avg delivery (min)"),
    ("drive_per_delivery", "Drive per delivery (min)"),
    ("unassigned_count", "Unassigned"),
]

# Chart style: the first three slots of a colorblind-validated categorical palette,
# recessive axes and grid, text in ink colors rather than series colors.
COLORS = {"baseline": "#2a78d6", "greedy": "#eb6834", "full": "#1baf7a"}
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
plt.rcParams.update(
    {
        "figure.facecolor": "#fcfcfb",
        "axes.facecolor": "#fcfcfb",
        "axes.edgecolor": GRID,
        "axes.labelcolor": MUTED,
        "axes.titlecolor": INK,
        "axes.titlesize": 11,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "legend.frameon": False,
        "font.size": 9,
    }
)


def scenario(n_orders, seed, n_drivers=None):
    """A seeded request and its OSRM matrix, cached on disk."""
    n_drivers = n_drivers or default_drivers(n_orders)
    request = generate(n_orders, n_drivers, seed)
    path = CACHE / f"{n_orders}-{n_drivers}-{seed}.npy"
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        np.save(path, matrix(points(request), get_settings().osrm_url))
    return request, np.load(path)


def timed_plan(request, strategy, T, cfg):
    start = time.perf_counter()
    response = plan(request, strategy, lambda _: T, cfg)
    return response, time.perf_counter() - start


def mean_sd(values) -> str:
    return f"{statistics.mean(values):.1f} ± {statistics.stdev(values):.1f}"


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per OSRM call is noise
    RESULTS.mkdir(exist_ok=True)
    cfg = PlanConfig()  # the solver's defaults, same as the API's

    rows = []
    for n in SIZES:
        for seed in SEEDS:
            request, T = scenario(n, seed)
            for strategy in STRATEGIES:
                response, seconds = timed_plan(request, strategy, T, cfg)
                rows.append(
                    {"size": n, "drivers": default_drivers(n), "seed": seed, "strategy": strategy}
                    | response.metrics.model_dump()
                    | {"seconds": round(seconds, 2)}
                )
                logging.info("%d orders, seed %d, %s: %.1f s", n, seed, strategy, seconds)

    with open(RESULTS / "results.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    write_table(rows)
    bar_charts(rows, METRICS[1:4], "metrics.png")  # the letter's three
    bar_charts(rows, [METRICS[0], METRICS[4], METRICS[5]], "fairness.png")
    runtime_chart(cfg)


def group(rows, n, strategy, key):
    return [r[key] for r in rows if r["size"] == n and r["strategy"] == strategy]


def write_table(rows):
    header = ["Orders", "Drivers", "Strategy"] + [label for _, label in METRICS]
    lines = [
        f"Mean ± SD over {len(SEEDS)} seeds, real OSRM road times, default settings.",
        "",
        "| " + " | ".join(header) + " |",
        "|" + " --- |" * len(header),
    ]
    for n in SIZES:
        for s in STRATEGIES:
            cells = [mean_sd(group(rows, n, s, key)) for key, _ in METRICS]
            lines.append(f"| {n} | {default_drivers(n)} | {s} | " + " | ".join(cells) + " |")
    (RESULTS / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def bar_charts(rows, metrics, filename):
    """One panel per metric: bars grouped by size, one color per strategy, SD as whiskers."""
    fig, axes = plt.subplots(1, len(metrics), figsize=(4 * len(metrics), 3.4))
    x, width = np.arange(len(SIZES)), 0.26
    for ax, (key, label) in zip(axes, metrics, strict=True):
        for k, s in enumerate(STRATEGIES):
            values = [group(rows, n, s, key) for n in SIZES]
            ax.bar(
                x + (k - 1) * width,
                [statistics.mean(v) for v in values],
                width * 0.92,  # a sliver of surface between neighbouring bars
                yerr=[statistics.stdev(v) for v in values],
                color=COLORS[s],
                ecolor=MUTED,
                capsize=2,
                label=s,
            )
        ax.set_title(label, loc="left")
        ax.set_xticks(x, [f"{n} orders" for n in SIZES])
        ax.grid(axis="x", visible=False)
    axes[0].legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(RESULTS / filename, dpi=150)
    plt.close(fig)


def runtime_chart(cfg):
    """Seconds to plan vs order count (seed 0), the measured side of the Big-O claim."""
    fig, ax = plt.subplots(figsize=(6, 3.6))
    for s in ["greedy", "full"]:
        seconds = []
        for n in RUNTIME_SIZES:
            request, T = scenario(n, seed=0)
            seconds.append(timed_plan(request, s, T, cfg)[1])
            logging.info("runtime: %d orders, %s: %.1f s", n, s, seconds[-1])
        ax.plot(RUNTIME_SIZES, seconds, "o-", color=COLORS[s], lw=2, ms=5, label=s)
        ax.annotate(f"{seconds[-1]:.0f} s", (RUNTIME_SIZES[-1], seconds[-1]), color=INK,
                    xytext=(6, 0), textcoords="offset points", va="center")  # fmt: skip
    ax.set_title("Seconds to plan one day (seed 0)", loc="left")
    ax.set_xlabel("Orders (drivers: about one per 25 orders)")
    ax.set_xticks(RUNTIME_SIZES)
    ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(RESULTS / "runtime.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
