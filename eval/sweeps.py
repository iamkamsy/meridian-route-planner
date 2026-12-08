"""Two settings measured instead of guessed, with the full planner over 5 seeds.

- Slack, on 50 orders: the late rate at promise slack 15/30/45/60 -> slack.png. The default
  is the smallest slack with a late rate at or under 5%.
- Fridge buffer, on 200 orders: plans made at buffer 0/5/10, replayed 500 times each through
  the simulator -> buffer.png: the chance of a real fridge breach vs. the driving it costs.
  At 50 orders no fridge stop gets within 18 minutes of the limit, so the buffer never binds.

Writes sweeps.md beside the charts. Run: uv run python -m eval.sweeps
"""

import logging
import statistics
from dataclasses import replace

import matplotlib.pyplot as plt

from eval.evaluate import COLORS, INK, MUTED, RESULTS, SEEDS, mean_sd, scenario
from meridian.planner import plan
from meridian.settings import PlanConfig
from meridian.simulate import replay

SLACK_ORDERS, BUFFER_ORDERS = 50, 200
SLACKS = [15, 30, 45, 60]
BUFFERS = [0, 5, 10]
TARGET = 0.05  # late rate the slack default must meet


def slack_sweep(base: PlanConfig) -> tuple[dict, int | None]:
    rates = {}
    for slack in SLACKS:
        cfg = replace(base, promise_slack=slack)
        rates[slack] = []
        for seed in SEEDS:
            request, T = scenario(SLACK_ORDERS, seed)
            m = plan(request, "full", lambda _, T=T: T, cfg).metrics
            rates[slack].append(m.late_count / m.delivered)
        logging.info("slack %d: late rate %.1f%%", slack, 100 * statistics.mean(rates[slack]))
    chosen = next((s for s in SLACKS if statistics.mean(rates[s]) <= TARGET), None)
    return rates, chosen


def buffer_sweep(base: PlanConfig) -> dict:
    out = {b: {"breach": [], "extra_drive": []} for b in BUFFERS}
    for seed in SEEDS:
        request, T = scenario(BUFFER_ORDERS, seed)
        drive0 = None
        for b in BUFFERS:
            cfg = replace(base, fridge_buffer=b)
            response = plan(request, "full", lambda _, T=T: T, cfg)
            drive = response.metrics.total_drive_min
            drive0 = drive if drive0 is None else drive0
            out[b]["breach"].append(replay(request, response, T, cfg, seed=seed).fridge_breach_rate)
            out[b]["extra_drive"].append(drive - drive0)
        logging.info("buffer sweep: seed %d done", seed)
    return out


def slack_chart(rates, chosen):
    fig, ax = plt.subplots(figsize=(6, 3.6))
    means = [100 * statistics.mean(rates[s]) for s in SLACKS]
    sds = [100 * statistics.stdev(rates[s]) for s in SLACKS]
    ax.errorbar(SLACKS, means, yerr=sds, fmt="o-", color=COLORS["full"], ecolor=MUTED,
                lw=2, ms=6, capsize=3, label="full planner")  # fmt: skip
    ax.axhline(100 * TARGET, color=MUTED, lw=1, ls="--")
    ax.annotate("5% target", (SLACKS[-1], 100 * TARGET), color=MUTED, xytext=(0, 4),
                textcoords="offset points", ha="right")  # fmt: skip
    if chosen is not None:
        k = SLACKS.index(chosen)
        ax.annotate(f"default: {chosen} min", (chosen, means[k]), color=INK, xytext=(8, 8),
                    textcoords="offset points")  # fmt: skip
    ax.set_title(f"Late deliveries by promise slack ({SLACK_ORDERS} orders, 5 seeds)", loc="left")
    ax.set_xlabel("Promise slack (minutes added to each promise)")
    ax.set_ylabel("Late rate (% of delivered)")
    ax.set_xticks(SLACKS)
    fig.tight_layout()
    fig.savefig(RESULTS / "slack.png", dpi=150)
    plt.close(fig)


def buffer_chart(out):
    """Two panels, one measure each: never two y-scales on one axis."""
    fig, (left, right) = plt.subplots(1, 2, figsize=(8, 3.4))
    for ax, key, title in [
        (left, "breach", "Replays with a fridge breach (%)"),
        (right, "extra_drive", "Extra drive vs. buffer 0 (min)"),
    ]:
        scale = 100 if key == "breach" else 1
        means = [scale * statistics.mean(out[b][key]) for b in BUFFERS]
        sds = [scale * statistics.stdev(out[b][key]) for b in BUFFERS]
        ax.bar(BUFFERS, means, 2.5, yerr=sds, color=COLORS["full"], ecolor=MUTED, capsize=3)
        ax.set_xticks(BUFFERS)
        ax.set_title(title, loc="left")
        ax.set_xlabel(f"Fridge buffer (min under the 60-min limit), {BUFFER_ORDERS} orders")
        ax.grid(axis="x", visible=False)
    fig.tight_layout()
    fig.savefig(RESULTS / "buffer.png", dpi=150)
    plt.close(fig)


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per OSRM call is noise
    RESULTS.mkdir(exist_ok=True)
    base = PlanConfig()

    rates, chosen = slack_sweep(base)
    slack_chart(rates, chosen)
    out = buffer_sweep(base)
    buffer_chart(out)

    lines = [
        f"Full planner, mean ± SD over {len(SEEDS)} seeds.",
        "",
        f"Promise slack, {SLACK_ORDERS} orders:",
        "",
        "| Slack (min) | Late rate (%) |",
        "| --- | --- |",
        *[f"| {s} | {mean_sd([100 * r for r in rates[s]])} |" for s in SLACKS],
        "",
        f"Smallest slack with a late rate ≤ {TARGET:.0%}: {chosen or 'none of those tried'}.",
        "",
        f"Fridge buffer, {BUFFER_ORDERS} orders, each plan replayed 500 times:",
        "",
        "| Fridge buffer (min) | Replays with a breach (%) | Extra drive vs. buffer 0 (min) |",
        "| --- | --- | --- |",
        *[
            f"| {b} | {mean_sd([100 * r for r in out[b]['breach']])}"
            f" | {mean_sd(out[b]['extra_drive'])} |"
            for b in BUFFERS
        ],
    ]
    (RESULTS / "sweeps.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
