# Meridian Route Planner

Plans a pharmacy's delivery runs for one day: which driver takes which orders, in what order, across several trips, while respecting vehicle capacity, delivery promises and a 60-minute limit on refrigerated items.

Work in progress. The full write-up (problem model, algorithm, evaluation, design decisions, AI usage) lands before submission.

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12 (uv installs it if missing).

```bash
uv sync
cp .env.example .env
uv run pytest
```
