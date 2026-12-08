# Meridian Route Planner

Plans a pharmacy's delivery day: which driver takes which orders, in what order, across several trips, while respecting vehicle capacity, shift hours, delivery promises and a 60-minute limit on refrigerated items. It runs on real Houston road times from a local OSRM server, has a REST API with live re-planning, and a map UI.

Underneath it's a **vehicle routing problem with time windows**, plus three complications: drivers make several trips a day (multi-trip), each driver can carry only so much (capacity), and refrigerated orders must be delivered within 60 minutes of leaving the pharmacy.

**Results** (real Houston road times, 5 seeds each): on 50-order days the planner drives 28% less than the one-order-per-trip baseline and is late on 2.4 deliveries instead of 11.8. On 200-order days it delivers all 200 orders where the baseline drops 73, at less than half the driving per delivery (9.0 vs. 19.8 min). Every plan keeps every refrigerated order inside the 60-minute limit and every driver inside capacity and shift.

- [Quick start](#quick-start)
- [The problem and my assumptions](#the-problem-and-my-assumptions)
- [How it works](#how-it-works)
- [A day traced by hand](#a-day-traced-by-hand)
- [Evaluation](#evaluation)
- [API](#api)
- [Design decisions](#design-decisions)
- [Testing](#testing)
- [AI usage](#ai-usage)
- [What I'd do next](#what-id-do-next)
- [Repo layout](#repo-layout)

## Quick start

Needs Docker, plus [uv](https://docs.astral.sh/uv/) for running Python on the host.

```bash
docker compose up --build
```

Then open <http://localhost:8000> for the map and <http://localhost:8000/docs> for the interactive API docs.

The first start downloads the Texas OpenStreetMap extract (about 730 MB), cuts it to a box around Houston and builds the routing graph. That takes a few minutes and happens once: the graph lives in a Docker volume, so later starts take seconds.

**In the UI:** pick a size and seed and press Plan. Each driver's runs are drawn in their own color on real roads, stops are numbered in delivery order, fridge orders have a snowflake and late stops a red ring. The metrics panel compares all three strategies. To re-plan, move the "now" slider into the day and click the map to drop a new order: runs that already left turn dashed, and orders that moved pulse. The driver timeline shows each driver's day as a row: a bar per run, a white tick per delivery (red if late) and a line at "now". Its **offline** button takes a driver off shift at "now" and re-plans their remaining orders onto the others.

**Without Docker** (unit tests, no OSRM needed):

```bash
uv sync
uv run pytest
```

**With OSRM running** (`docker compose up -d osrm`):

```bash
uv run pytest -m integration          # the real-OSRM tests, from the host
uv run python -m eval.evaluate        # results table, metric charts, runtime chart
uv run python -m eval.sweeps          # slack and fridge-buffer sweeps
uv run python -m eval.rolling         # offline /plan vs. replanning as orders arrive
uv run python scripts/calibrate.py    # straight-line vs. road-time calibration
```

The evaluation caches each scenario's OSRM matrix in `eval/.cache/`, so re-runs only cost the solving. For frontend work, `npm run dev` in `frontend/` starts Vite with `/api` proxied to port 8000.

Settings live in `.env` (copy `.env.example`; every value there is the default, so you only need the ones you change).

## The problem and my assumptions

**Inputs:** one pharmacy, a list of drivers (shift start and end, capacity) and the day's orders (location, size, refrigerated or not, when it was placed, optionally when it's ready and when it's promised). **Output:** each driver's day as a sequence of runs, each run an ordered list of stops with an ETA, plus every order that couldn't be served with the reason why.

### Hard and soft rules

| Rule | Kind | If broken |
| --- | --- | --- |
| A run's load ≤ the driver's capacity | Hard | Never allowed |
| A refrigerated order is handed over within 60 min of its run leaving the pharmacy | Hard | Never allowed |
| A run leaves after the driver's shift starts, and the driver is back by shift end | Hard | Never allowed |
| A run can't leave before all its orders are packed (`ready_at`) | Built in | Departure is computed to satisfy it |
| An order is delivered by its promise (`promised_by`) | Soft | Counts as late minutes |

Promises are soft on purpose. A pharmacy would rather deliver late than not at all, the planner can still produce a plan on a bad day, and "late deliveries" stays a meaningful number to compare against the baseline. The refrigerated limit is hard because it's about the medicine, not the customer's patience.

### Assumptions

- **"Within 60 minutes of pickup."** Everything is picked up at the pharmacy, so pickup means the run's departure, after loading. The clock stops when the handoff finishes (arrival + 3 min service), not on arrival: the stricter reading.
- **The planner aims for 50 minutes, not 60.** A 10-minute fridge buffer covers real-world delays; see [why 10](#why-the-fridge-buffer-is-10-minutes).
- **One pharmacy, one day.** No shift or run crosses midnight. Every run starts and ends at the pharmacy.
- **Delivered = arrival + service time.** One definition, used for lateness, the fridge rule and average delivery time.
- **Orders arrive through the day** (placed 08:00–14:00) and are ready 10 minutes after they're placed. A run leaves at `max(driver back, latest ready_at in the run) + loading`, where loading is 5 min per run + 1 min per order.
- **A promise is fixed when the order is placed:** `ready_at + direct drive from the pharmacy + service + 30 min slack`. It depends only on that order, never on the plan. A promise built from the plan's own route would make every stop on time by definition.
- **Promises have no earliest time.** "By 3:30", not a slot, so drivers never wait at a door.
- **Capacity is one number.** Orders are size 1, 2 or 3 (small, medium, large); drivers carry 12 units by default. There's no separate cooler limit.
- **Travel times are OSRM's free-flow road times, rounded up to whole minutes.** Real roads, no traffic model. Rounding up makes ETAs err late, never early. OSRM is assumed to always be available.
- **`/plan` is offline:** it sees every order of the day up front, including ones placed later. `ready_at` stops an order leaving before it exists, but earlier runs can still be shaped around it. `/replan` is the online path, and [offline vs. rolling planning](#offline-vs-rolling-planning) measures the difference.
- **Data is synthetic:** a made-up central Houston pharmacy with customers in 3–5 clusters within 12 km, sizes 60/30/10%, 15% refrigerated, drivers on 08:00–16:00 shifts.

## How it works

```text
request ──► fill defaults ──► set aside the impossible ──► construct ──► improve ──► response
                                  (reason codes)            (greedy)    (2-opt,
                                                                         relocate)
                    every step asks simulate_day: "is this allowed, and what does it cost?"
```

### The checking function

`simulate_day` in [meridian/schedule.py](meridian/schedule.py) is the heart of the system. Given one driver's runs, it plays the day forward and returns every departure, ETA, delivery and return time, the late and drive minutes, and a list of the rules broken. It never stops early and never throws: it reports, and callers decide.

Construction, improvement, the baseline, replan, the metrics, the noise simulator and the tests all call it, and nothing else computes a time. That's the one design choice everything else rests on: the rules live in one place, so a strategy can't accidentally get easier rules than another.

### The objective

Plans are compared as a tuple, in order: **(orders left unassigned, late minutes, drive minutes)**. Unassigned comes first so the solver can never "fix" lateness by dropping an order it could deliver. Late minutes (not late count) let the search see a stop getting less late even before it's on time. Drive minutes break ties. A strict order is easier to defend than a weighted sum with a tuned weight.

### The algorithm

1. **Set aside orders that can never be served**, each with a reason code, by simulating the order alone for each driver:

   | Code | Meaning |
   | --- | --- |
   | `EXCEEDS_ALL_CAPACITY` | Bigger than every driver's capacity |
   | `REFRIGERATED_UNREACHABLE` | Even a direct trip breaks the fridge limit |
   | `NO_SHIFT_FITS` | No driver can load, deliver and get back within their shift |
   | `NO_ROOM_LEFT` | Servable alone, but every driver's day is full (decided during construction) |

2. **Greedy construction** ([construct.py](meridian/construct.py)). Sort orders by urgency: refrigerated first, then earliest promise, then ID. For each order, try every position in every run of every driver, plus a new run at the end of each driver's day. Price each by simulating that driver's whole day (inserting into run 1 delays runs 2 and 3) and keep the cheapest one with no broken rules. A new run competes on cost with the existing slots, so a fresh on-time run can beat a late slot in a run that's already planned.

3. **Local search** ([improve.py](meridian/improve.py)), up to 50 passes:
   - **2-opt** inside each run: reverse a stretch of stops, which removes route crossings.
   - **Relocate**: take each order out and put it in its cheapest place in any run of any driver, or a new run. Runs left empty are removed.
   - **Re-insert**: retry every `NO_ROOM_LEFT` order, since the moves may have freed space.

   A move is kept only if it breaks no rule and strictly lowers the cost. Stop when a full pass changes nothing.

Everything is deterministic: ties go to the lowest ID, scans run in ID order and the search stops on a pass budget, not a clock. The same input always gives the same plan.

### Re-planning

`POST /api/replan` takes the day's full order list, the current time and the previous plan. Runs whose **loading has started** by `now` are frozen exactly as they were: the driver is loading or on the road with those orders. Each driver becomes available again at `max(now, shift start, return from their last frozen run)`. Everything else, meaning runs still on paper plus the new orders, is planned again with the full strategy.

A run that hasn't started loading is just a plan: reshuffling it costs nobody anything, and the new order gets the best spot rather than a squeezed one. The request is self-contained, so there's no database and nothing to drift out of sync.

The design originally froze only runs that had **left**. The rolling evaluation showed why that's wrong: a run being loaded was re-planned from `now`, which restarted its loading. At 200 orders a new order arrives about every 2 minutes and a run takes 6+ minutes to load, so runs kept getting pushed back and rarely left; one replayed day delivered 76 of 200 orders. Freezing from the start of loading fixed it, and a test pins it.

**A driver goes offline.** The optional `offline` list names drivers who stop at `now`. Each one finishes the run they're loading or driving (it's frozen like any other) and gets no new run, so their orders that hadn't left go to the other drivers through the same replan. Finishing the run rather than turning back keeps the medicine moving: items brought back to the pharmacy would need re-checking and a fresh fridge window, which the model doesn't have. At least one driver must stay on shift.

### Complexity

With n orders and D drivers, one `simulate_day` call is O(n/D). Construction tries O(n) positions for each of n orders: O(n³/D). A relocate pass is the same order, times at most 50 passes. Capacity and the fridge limit keep runs short (about 4–8 stops), so 2-opt is cheap and the cross-run moves dominate. The measured runtime backs this up:

![Runtime vs. number of orders](eval/results/runtime.png)

Measured on seed 0 with about one driver per 25 orders: greedy plans 200 orders in 0.9 s and 300 in 2.1 s; the full planner takes 14.3 s and 61.7 s. Across the five 200-order seeds, the full planner takes 10–22 s (15 s mean). 400 orders took 227 s, so the chart stops at 300, as decided before measuring.

**What breaks at 2,000 orders:** about 4 million `simulate_day` calls per pass, minutes per pass in Python. The fixes, by payoff: only try positions near each order's 20 nearest neighbors (O(n) candidates become O(1)), re-simulate only from the changed run onward, then compile the hot loop with numba. The structure stays the same; the search gets narrower.

## A day traced by hand

One driver, two runs, five stops. This exact day is asserted minute for minute in [tests/test_schedule.py](tests/test_schedule.py).

| Order | Placed | Ready | Promised | Note |
| --- | --- | --- | --- | --- |
| A | 8:00 | 8:10 | 9:20 | refrigerated |
| B | 8:10 | 8:20 | 9:20 | |
| C | 8:20 | 8:30 | 10:00 | |
| D | 8:30 | 8:40 | 10:00 | |
| E | 8:40 | 8:50 | 9:50 | |

Drive times (min): pharmacy→A 12, A→B 9, B→pharmacy 14, pharmacy→C 10, C→D 7, D→E 11, E→pharmacy 15.

**Run 1 (A, B).** It waits for B, the last order packed, at 8:20. Loading takes 5 + 2 × 1 = 7 min, so it leaves at **8:27**. A: arrive 8:39, handed over 8:42. The fridge clock reads 15 of the 50 minutes the planner allows. B: arrive 8:51, handed over 8:54. Back at the pharmacy at **9:08**.

**Run 2 (C, D, E).** Every order is ready, but the driver isn't back until 9:08. Loading takes 5 + 3 = 8 min, so it leaves at **9:16**. C: 9:26 → 9:29. D: 9:36 → 9:39. E: arrive 9:50, handed over **9:53**, three minutes after its 9:50 promise. Back at **10:08**.

**Result:** no broken rules, 3 late minutes (one late delivery), 78 minutes of driving (35 + 43). E's lateness is soft: it costs late minutes in the objective, it doesn't make the day invalid. A refrigerated order handed over at minute 51 would.

## Evaluation

[eval/evaluate.py](eval/evaluate.py) runs three strategies on the same seeded scenarios, with the same checking function and metrics code, so any difference comes from the algorithm and not the bookkeeping:

| Strategy | What runs |
| --- | --- |
| `baseline` | The brief's baseline: one order per trip, in the order placed, each to the driver who can leave soonest. Same hard rules. |
| `greedy` | Set-aside + greedy construction |
| `full` | Set-aside + greedy construction + local search |

Sizes are 10, 50 and 200 orders with 2, 4 and 8 drivers, each on 5 seeds, on real OSRM road times. Every number is mean ± standard deviation over the seeds.

**Metric definitions.** *Total drive*: every travel leg including returns to the pharmacy, excluding loading and service. *Late deliveries*: stops handed over after `promised_by`. *Average delivery*: mean of (handed over − placed) over delivered orders, the customer's view of how long it took. *Delivered* and *drive per delivery* sit beside every metric, so no strategy looks good by delivering less.

| Orders | Drivers | Strategy | Delivered | Total drive (min) | Late deliveries | Avg delivery (min) | Drive per delivery (min) | Unassigned |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 2 | baseline | 10.0 ± 0.0 | 191.2 ± 32.6 | 0.6 ± 1.3 | 32.4 ± 7.4 | 19.1 ± 3.3 | 0.0 ± 0.0 |
| 10 | 2 | greedy | 10.0 ± 0.0 | 159.6 ± 17.7 | 1.0 ± 1.4 | 42.9 ± 8.8 | 16.0 ± 1.8 | 0.0 ± 0.0 |
| 10 | 2 | full | 10.0 ± 0.0 | 159.8 ± 20.8 | 0.8 ± 1.3 | 41.8 ± 8.7 | 16.0 ± 2.1 | 0.0 ± 0.0 |
| 50 | 4 | baseline | 50.0 ± 0.0 | 995.0 ± 120.8 | 11.8 ± 16.7 | 45.1 ± 17.1 | 19.9 ± 2.4 | 0.0 ± 0.0 |
| 50 | 4 | greedy | 50.0 ± 0.0 | 752.2 ± 92.3 | 3.6 ± 7.5 | 45.4 ± 5.0 | 15.0 ± 1.8 | 0.0 ± 0.0 |
| 50 | 4 | full | 50.0 ± 0.0 | 715.8 ± 96.0 | 2.4 ± 4.8 | 43.9 ± 2.5 | 14.3 ± 1.9 | 0.0 ± 0.0 |
| 200 | 8 | baseline | 127.4 ± 8.4 | 2515.8 ± 88.9 | 111.0 ± 8.0 | 136.6 ± 2.9 | 19.8 ± 2.0 | 72.6 ± 8.4 |
| 200 | 8 | greedy | 199.8 ± 0.4 | 1936.0 ± 114.0 | 163.6 ± 4.3 | 71.4 ± 7.0 | 9.7 ± 0.6 | 0.2 ± 0.4 |
| 200 | 8 | full | 200.0 ± 0.0 | 1804.4 ± 110.2 | 142.0 ± 5.6 | 64.0 ± 4.1 | 9.0 ± 0.5 | 0.0 ± 0.0 |

![Metrics by strategy](eval/results/metrics.png)

![Delivered and drive per delivery](eval/results/fairness.png)

What the table says:

- **Batching is the big win.** Against the baseline, the full planner cuts total driving by 16% at 10 orders and 28% at 50, and cuts late deliveries from 11.8 to 2.4 at 50.
- **At 200 orders the baseline can't keep up.** One trip per order doesn't fit 200 orders into 8 drivers' shifts, so it drops 73 of them. Its raw drive total and lateness look smaller only because it delivers 36% less. Drive per delivery is the fair comparison: 19.8 min for the baseline, 9.0 for the full planner, which delivers every order.
- **Local search earns its runtime at scale.** At 50 orders `full` drives 5% less than `greedy` with fewer late deliveries; at 200 it drives 7% less, is late on 22 fewer stops and delivers the one order greedy left out. At 10 orders there's almost nothing left to fix. `full` never scores worse than `greedy` on the objective, which a test checks across 20 seeds.
- **200 orders on 8 drivers is a stretched day.** Even the full planner delivers most orders after their promise there. Promises use the slack tuned on 50-order days (12.5 orders per driver; see below), and at 25 orders per driver most of them can't be kept. The planner delivers everything anyway, as late as it must, because the objective ranks unassigned orders above lateness. A real pharmacy would add a driver or promise later on busy days.
- **Batching makes some customers wait.** Average delivery time isn't in the objective: the planner cares that each order beats its promise, then about driving. So at 10 orders the average rises from 32 to 42 min against the baseline, because an order may wait for others to share its run.

### Offline vs. rolling planning

`/plan` sees the whole day at 08:00, which a real pharmacy can't. [eval/rolling.py](eval/rolling.py) replays each scenario the way a dispatcher would live it: at every order's `placed_at` it calls replan with only the orders placed so far, so runs commit as they're loaded and later orders have to fit around them. Same scenarios, full strategy, 5 seeds; both deliver every order ([full table](eval/results/rolling.md)):

| Orders | Planning | Total drive (min) | Late deliveries | Late minutes | Avg delivery (min) |
| --- | --- | --- | --- | --- | --- |
| 10 | offline | 159.8 ± 20.8 | 0.8 ± 1.3 | 22.0 ± 39.9 | 41.8 ± 8.7 |
| 10 | rolling | 173.6 ± 30.1 | 0.4 ± 0.9 | 1.0 ± 2.2 | 35.9 ± 4.7 |
| 50 | offline | 715.8 ± 96.0 | 2.4 ± 4.8 | 23.6 ± 52.2 | 43.9 ± 2.5 |
| 50 | rolling | 734.4 ± 97.6 | 1.8 ± 3.5 | 4.8 ± 10.2 | 43.7 ± 2.8 |
| 200 | offline | 1804.4 ± 110.2 | 142.0 ± 5.6 | 2568.8 ± 624.7 | 64.0 ± 4.1 |
| 200 | rolling | 2095.2 ± 122.8 | 124.8 ± 21.0 | 1585.8 ± 478.2 | 58.8 ± 3.5 |

- **Knowing the future buys less driving, not a better plan.** I expected the offline plan to be a ceiling for the rolling one. It isn't: at 200 orders the rolling replay is late on 17 fewer stops with 38% fewer late minutes (the objective's second term), and drives 16% more. At 10 and 50 orders lateness is within noise and rolling drives 3–9% more.
- **Why, most likely:** offline construction sees the whole day, and on an overloaded day it packs orders into fewer, longer runs (about 45 against 58 at 200 orders). Local search moves one order at a time and can open a new run only at the end of a driver's day, so it can't split a packed run in the middle. Rolling commits smaller runs as orders arrive, which sends drivers out sooner.
- **So the 200-order `full` row in the main table isn't the best this planner can do.** Two cheap fixes: a move that splits a run, or starting the offline search from the rolling plan and keeping whichever scores better.
- **Replaying is fast:** a 200-order day is about 200 replans and takes 2–3 s, because each replan only re-plans what hasn't started loading.

### Real-world noise

[meridian/simulate.py](meridian/simulate.py) replays a finished plan 500 times with randomness the planner doesn't see: each leg × a lognormal factor (median 1, σ 0.2, so delays are likelier than speedups), handoffs around 3 min with 10% of stops taking 5 min longer, and late returns pushing back the driver's next run. It keeps the runs and stop order fixed and only lets the times move, through `simulate_day`, so a breach here is judged against the real 60-minute limit.

### Why the fridge buffer is 10 minutes

The planner aims for 60 − buffer minutes on refrigerated stops. The sweep in [eval/sweeps.py](eval/sweeps.py) makes 200-order plans at buffer 0, 5 and 10 and replays each 500 times:

| Fridge buffer (min) | Replays with a fridge breach (%) | Extra drive vs. buffer 0 (min) |
| --- | --- | --- |
| 0 | 52.3 ± 36.9 | 0.0 ± 0.0 |
| 5 | 27.5 ± 24.4 | -2.8 ± 24.8 |
| 10 | 7.8 ± 8.1 | -3.8 ± 24.9 |

![Fridge buffer: breach rate and extra driving](eval/results/buffer.png)

At buffer 5 (the first default), about one noisy day in four had a real fridge breach somewhere. Buffer 10 cuts that to under one in ten, and the driving it costs is within noise. A breach is a medicine-safety failure, while a tighter target only rules out a few slow-but-legal fridge stops, so I raised the default to 10. The cost shows up in lateness, not driving: on 200-order days the full planner is late on 142 deliveries at buffer 10 against 136 at buffer 5 (SD about 6), and drives the same. At 50 orders the buffer never binds: no fridge stop gets anywhere near the limit.

### Why the promise slack is 30 minutes

The slack in each promise was swept at 15/30/45/60 minutes on 50 orders, and the default is the smallest value that keeps the full planner's late rate at or under 5%:

| Slack (min) | Late rate, full planner (%) |
| --- | --- |
| 15 | 49.2 ± 13.4 |
| 30 | 4.8 ± 9.7 |
| 45 | 3.2 ± 7.2 |
| 60 | 1.6 ± 3.6 |

30 minutes passes narrowly, and one seed of five is still 22% late at 30.

![Late rate vs. promise slack](eval/results/slack.png)

### Why OSRM and not straight-line distance

[scripts/calibrate.py](scripts/calibrate.py) compares the usual shortcut (straight-line distance × 1.3 detour ÷ 40 km/h) with OSRM road times for all 40,200 point pairs of a 200-order scenario. The straight-line estimate is off by a **median 27%**, and by **55% at the 90th percentile**. It mostly overestimates (85% of pairs), because 40 km/h is slower than OSRM's free-flow road speeds. Either way, a 27% typical error would make the 60-minute fridge rule and every ETA unreliable.

![Straight-line vs. OSRM](eval/results/calibration.png)

## API

FastAPI, with interactive docs at `/docs`. Handlers only parse, call the planner, add road paths and return; no planning logic lives in [meridian/api.py](meridian/api.py).

| Method | Path | Body / query | Returns |
| --- | --- | --- | --- |
| `GET` | `/api/scenario` | `size` (1–500), `seed`, optional `drivers` | A synthetic day as a `PlanRequest`, with every `ready_at` and `promised_by` filled in |
| `POST` | `/api/plan` | `PlanRequest`; `?strategy=baseline\|greedy\|full` (default `full`) | `PlanResponse`: runs with stops and ETAs, unassigned orders with reasons, metrics, and each run's road path |
| `POST` | `/api/replan` | `ReplanRequest`: the `PlanRequest` fields plus `now`, `previous_plan` and optional `offline` (driver IDs that stop at `now`) | `PlanResponse` for the whole day, runs that started loading unchanged |

Times on the wire are ISO-8601 with an offset (`2026-11-24T09:15:00-06:00`) and come back on the same date and offset. Inside the solver everything is integer minutes since midnight. Plain integer minutes are also accepted, and then returned.

**Errors.** Bad input is a `422` from the Pydantic models, which are the trust boundary: duplicate IDs, coordinates out of range, a shift ending before it starts, `promised_by` before `ready_at`, times on different dates, an unknown strategy, `previous_plan` naming unknown IDs, a new order placed after `now`, `offline` naming an unknown driver or every driver, or more than 500 orders or 50 drivers. The size caps keep one request from stalling the server, since construction is O(n³). An order that can't be served is **not** an error: it comes back in `unassigned` with its reason code.

## Design decisions

The design was settled before any code, in six rounds of questions; [docs/decisions.md](docs/decisions.md) records every decision with its reason. The ones that shape the system most:

- **One checking function** that every component calls, so the rules live in one place.
- **Hard capacity, shift and fridge rules, soft promises**, with an objective that ranks unassigned, then late minutes, then driving.
- **Integer minutes inside the solver** and ISO-8601 only at the edge: exact comparisons at the 60-minute boundary, and hand traces that read cleanly.
- **A deterministic solver** (ties by ID, a pass budget instead of a clock). Real-world randomness lives in a separate simulator, so the solver stays testable and "what happens on a bad day" still gets a measured answer.
- **Defaults chosen from data:** the 30-minute promise slack and the 10-minute fridge buffer both come from sweeps.
- **A self-contained `/replan`**, with no database.



#### Why the UI's 200-order wait is accepted

At 200 orders the page waits about **36 seconds** before showing the plan (measured on Nov 22, at the 5-minute buffer). Plan requests all three strategies at once, so the wait is the slowest one, `full`. That breaks down as an OSRM table call for 201 points (4–6 s under Docker Desktop), the full planner's local search (15–34 s across seeds, 17 s mean, at that buffer), and the road path for each run. At 10 and 50 orders the page loads in about 4 seconds. At the 10-minute buffer the evaluation measures the planner at 10–22 s (15 s mean), so the wait is likely a little shorter now; I haven't re-timed the page.

I accepted it rather than tuning it, because:

- **The wait is the local search doing its job.** At 200 orders it's where `full` beats `greedy`: fewer late deliveries and less driving per delivery. Capping the passes for the API would make the UI show a different, worse plan than the one the evaluation reports.
- **200 orders in one request is the stress case.** A real pharmacy plans once in the morning, then re-plans one order at a time. In the demo, re-planning a 200-order day takes about 34 s for the same reason.
- **The fixes are known and contained**, if it ever matters: switch OSRM from MLD to its CH algorithm (built for table queries), compute the day's matrix once instead of once per strategy, show baseline and greedy as soon as they arrive instead of waiting for all three, and narrow the search with neighbor lists ([What I'd do next](#what-id-do-next)).

## Testing

```bash
uv run pytest                                          # 199 tests, ~45 s, no Docker or network
docker compose run --rm app pytest -m integration      # 3 tests against the real OSRM
```

Unit tests use small hand-written travel matrices, so every expected number can be checked by hand. CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs `ruff check`, `ruff format --check` and the unit tests on every push.

| File | What it proves |
| --- | --- |
| [test_schedule.py](tests/test_schedule.py) | `simulate_day` on hand-traced days: the worked example minute for minute, departure waits for the last `ready_at`, a fridge stop at exactly 50 min passes and at 51 fails, shift-end and capacity violations are reported |
| [test_constraints.py](tests/test_constraints.py) | **The brief's three rules, for every strategy, across seeds 0–19 at 10 and 50 orders:** no run over its driver's capacity, every refrigerated stop within the limit, and every order exactly once, either in a run or in `unassigned` with a reason. Plus one deliberately impossible order per reason code, determinism, and "full never scores worse than greedy" |
| [test_improve.py](tests/test_improve.py) | 2-opt untangles a zig-zag run (100 → 80 min), relocate moves an order out of the wrong run (128 → 88 min), moves that break shift end or capacity are refused, a left-out order is re-inserted |
| [test_replan.py](tests/test_replan.py) | Departed runs come back unchanged, and so does a run still being loaded when a new order arrives; no new run leaves before `now` or before its driver is back; every new order is placed or reported; re-planning at shift start equals a fresh plan; an offline driver keeps only the runs they'd started and their other orders go to the rest; `offline` must name known drivers and leave one on shift |
| [test_baseline.py](tests/test_baseline.py) | One stop per run, orders in the order placed, the same hard rules |
| [test_api.py](tests/test_api.py) | Every 422 case, one test each; the response shape for each strategy; an ISO round trip on another date and offset; same seed, same scenario; replan over HTTP. OSRM is swapped for a fake through FastAPI's dependency override |
| [test_simulate.py](tests/test_simulate.py) | With the noise turned off, the replay equals the plan; the same seed gives the same statistics |
| [test_osrm_integration.py](tests/test_osrm_integration.py) | Real OSRM: a square matrix, a plausible downtown-to-Hobby drive time (catches swapped lat/lng), a road path that bends |

## AI usage


### The design 

Before any code, I spent four days in a chat with Claude working through the design in six rounds: foundations, rules and data, the algorithm, the API, the frontend and workflow, and a final readiness review. Claude's job was to ask one pointed question at a time; my job was to make each call and say why. Several questions came back in a later round once their consequences were clearer (the promise formula, the improvement moves, calibration).

Every settled answer went into a design document as it was made, one row per decision with its reason. That record is [docs/decisions.md](docs/decisions.md), and it's what this README's design sections are built from. Where a later measurement changed a decision, both the original call and the measured value are there.

### The code was written by Claude and reviewed by me


How I kept it understandable, and checked it was right:

- **The design came first and was mine.** Every rule, formula and trade-off above was decided before the code existed, so reviewing the code meant checking it against decisions I'd already made.
- **One worked example ties it together.** The [hand-traced day](#a-day-traced-by-hand) is in the design, in this README and in a test that asserts it minute for minute.
- **Tests use numbers you can check by hand**, and the brief's three rules run across 20 seeds for every strategy.
- **Guardrails in every plan:** only `simulate_day` computes a time, the solver never touches the network, no dependencies beyond an agreed list, and any change from the design logged with its reason before the code that relies on it.

### Where AI was wrong

- **The direction of the straight-line error.** The first project plan said straight-line estimates are *optimistic* because real roads detour. Calibration showed the opposite for these settings: the estimate is *too slow* on 85% of pairs, because 40 km/h undershoots OSRM's free-flow speeds. The case for OSRM still holds (27% median error), but the stated reason was wrong.
- **Invented promise tiers.** An early draft generated promises from 60/120/240-minute tiers with no source. The grill caught it, and promises became a formula from each order's own drive time.
- **A new run only as a fallback.** The first construction design tried a new run only when no existing run fit. Since lateness is soft, a late slot always "fit", so a fresh on-time run would never even be compared. Fixed before coding: a new run is now always a candidate.
- **Estimates that measurement corrected:** the baseline was expected to drop about half of 200 orders (it drops 73, about 36%); the slack default was guessed at 45 (measured 30); the fridge buffer started at 5 (measured 10); the 400-order runtime was estimated from O(n³) at about 8× the 200-order time (it took 227 s, so the chart stops at 300).
- **Things that met the real world:** the first OSRM client used httpx's default 5-second timeout, and a 201-point table call takes 4–6 s, so a 200-order run failed; the timeout is now 60 s. The design named BBBike's Houston extract, which no longer exists (the build cuts Houston out of Geofabrik's Texas extract instead), and CARTO basemap tiles, which now need an API key.

## What I'd do next

- **Close the gap the rolling evaluation found:** a move that splits a packed run, or start the offline search from the rolling plan and keep the better one ([why](#offline-vs-rolling-planning)).
- **A driver who stops mid-run:** an offline driver now finishes the run they're on. Turning back would need the items returned to the pharmacy and a fresh fridge window.
- **Faster search for larger days:** neighbor lists, incremental re-simulation from the changed run onward, then numba. Also OSRM's CH algorithm and one shared matrix per request for the UI.
- **Regret insertion:** place first the order that would lose the most if its best spot were taken. Usually better than urgency order, but more to build and explain.
- **A swap move** (two orders in different runs trade places), which catches cases relocate can't.
- **Cooler capacity** as its own limit, checked in the same function.
- **Live ETAs** from driver GPS, and a traffic-aware travel source.
- **An OR-Tools comparison**, with drivers duplicated per possible trip since OR-Tools doesn't model multi-trip directly.

## Repo layout

```text
meridian/           the engine (one module per section above)
  models.py           request/response models, the 422 rules, ISO <-> minutes
  settings.py         .env -> PlanConfig, the solver's only configuration
  travel.py           the OSRM client (matrix and road paths); the only network code
  schedule.py         simulate_day, the objective and the metrics
  planner.py          plan(): fill defaults, set aside the impossible, run a strategy
  construct.py        greedy cheapest insertion
  improve.py          2-opt, relocate, re-insert
  baseline.py         one order per trip
  replan.py           freeze runs that started loading, re-plan the rest, drivers going offline
  scenario.py         seeded synthetic Houston days
  simulate.py         noisy replays of a finished plan
  api.py              FastAPI routes, serves the built frontend
eval/               evaluate.py, sweeps.py, rolling.py, results/ (committed)
scripts/            calibrate.py
frontend/           React + Vite + TypeScript + Tailwind + Leaflet
osrm/prepare.sh     builds the Houston routing graph
docs/decisions.md   every design decision and why
tests/
```
