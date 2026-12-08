"""How wrong would straight-line distance have been? The number behind choosing OSRM.

Compares the straight-line estimate (haversine x 1.3 at 40 km/h) with OSRM's road time for
every pair of points in the seeded 200-order scenario. Writes eval/results/calibration.md
and calibration.png. Never part of the planner.

Run: uv run python scripts/calibrate.py   (needs OSRM: docker compose up -d osrm)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))  # run as a script from the repo root

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from eval.evaluate import COLORS, INK, MUTED, RESULTS, scenario  # noqa: E402
from meridian.planner import points  # noqa: E402
from meridian.travel import straight_line  # noqa: E402


def main():
    request, road = scenario(200, seed=0)
    line = straight_line(points(request))
    off_diagonal = ~np.eye(len(road), dtype=bool)
    road, line = road[off_diagonal], line[off_diagonal]
    keep = road > 0  # two orders can snap to the same road point
    road, line = road[keep], line[keep]

    error = 100 * np.abs(line - road) / road
    median, p90 = np.median(error), np.percentile(error, 90)
    under = 100 * np.mean(line < road)
    summary = (
        f"Straight-line vs. OSRM road time over {road.size:,} point pairs "
        f"(200-order scenario, seed 0).\n\n"
        f"- Median error: {median:.0f}%\n"
        f"- 90th-percentile error: {p90:.0f}%\n"
        f"- Straight-line underestimates the road time on {under:.0f}% of pairs\n"
    )
    (RESULTS / "calibration.md").write_text(summary, encoding="utf-8")
    print(summary)

    fig, ax = plt.subplots(figsize=(5, 4.6))
    ax.scatter(road, line, s=4, alpha=0.15, color=COLORS["baseline"], linewidths=0)
    top = max(road.max(), line.max())
    ax.plot([0, top], [0, top], color=MUTED, lw=1, ls="--")
    ax.annotate("perfect agreement", (top, top), color=MUTED, ha="right", va="bottom")
    ax.set_title(f"Median error {median:.0f}%, 90th percentile {p90:.0f}%", loc="left",
                 color=INK)  # fmt: skip
    ax.set_xlabel("OSRM road time (min)")
    ax.set_ylabel("Straight-line estimate (min)")
    ax.set_aspect("equal")
    fig.tight_layout()
    fig.savefig(RESULTS / "calibration.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
