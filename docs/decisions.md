# Decision log

The design was settled before any code, in six rounds of "grilling" with Claude in chat (Nov 12–15): Claude asked one pointed question at a time, I answered or pushed back, and each settled answer went into a design doc with its reason. The chat itself isn't in this repo; this file is its record. Each row is a decision, what was decided, and why. Where a later measurement changed a value, the row says so.

## Round 1: foundations

| Topic | Decision | Why |
| --- | --- | --- |
| Objective | Lateness first, then driving time, compared in order, not as a weighted sum. | A late prescription is worse than extra driving. A strict order is easier to defend than a tuned weight. |
| Time in the solver | Integer minutes since midnight. ISO-8601 only at the API edge. One day, no midnight crossing. | Whole numbers compare exactly at the 60-minute and promise boundaries. Integer adds are the cheapest step in a function called hundreds of thousands of times. Hand traces read cleanly (540 = 9:00). |
| Order timing | `placed_at` (baseline order, metrics) and `ready_at` (earliest a run carrying it can leave, default `placed_at + 10`). | Without `ready_at` a run could leave before its items are packed. |
| Capacity | One integer size per order (1/2/3), one capacity per driver (default 12). | One dimension is easy to explain and enough for the capacity test. |
| Refrigerated rule (hard) | `delivered − departure ≤ 60`, where `delivered = arrival + service` and departure is the run leaving after loading. | "Within 60 minutes of pickup": everything is picked up at the pharmacy, so pickup is departure. Counting the handoff is the stricter, safer reading. |
| Delivery promise | One `promised_by` per order, open at the start. Drivers never wait. Missing it is soft: it counts as late. | Delivery promises "by 3:30", not a slot. No idle waiting keeps the checking function simple. |
| Fleet | Drivers may differ in shift and capacity. Every run starts and ends at the pharmacy. Back by shift end is hard. | Costs nothing extra in code, and "back by shift end" is what makes a shift real. |
| Service and loading | 3 min per stop. Loading 5 min per run + 1 per order. All in settings. | The evaluation can vary them without code changes. |
| Travel times | OSRM on the real road network. | Straight-line misses rivers, highways and dead ends. OSRM is free-flow, so the claim is road accuracy, not traffic. |
| Determinism | Same input, same plan: ties by ID, search stopped by a pass budget, not a clock. | Tests and bug reports reproduce on any machine. Randomness is simulated separately. |
| Replan state | `/replan` is self-contained: previous plan, current time and orders in the body. No database. | Easy to test, can't drift out of sync with a server. |

## Round 2: rules, data and runtime

| Topic | Decision | Why |
| --- | --- | --- |
| Objective (exact) | Plans compare as `(unassigned, late minutes, drive minutes)`. Reports show the late count. | Unassigned first stops the solver "fixing" lateness by dropping an order. Late minutes give the search a signal when a stop gets less late without becoming on time. |
| Cooler | No separate cooler capacity. An assumption and a next step. | Not the bottleneck for one pharmacy. The checking function owns every rule, so it's easy to add. |
| "Delivered" | `arrival + service`, used for lateness, the fridge rule and average delivery. | One definition in three places leaves nothing inconsistent. |
| OSRM setup | Local OSRM in Docker on a Houston extract, assumed always up: no retries or fallback. | The public demo server is rate-limited and outside our control. |
| Run departure | `max(driver back, latest ready_at in the run) + loading`. | "Wait for one more order or leave now?" becomes a choice about which orders share a run, priced by the checking function. |
| Replan freeze | Departed runs are frozen. Every run that hasn't left is re-planned with the new orders. | No driver has left with those orders, so reshuffling them costs nothing. (Changed after measuring: frozen from the start of loading, see below.) |
| Baseline | Orders by `placed_at`, each to the driver who can leave soonest, same hard rules and checking function. | Sharing the checking function makes the comparison like for like. |
| Real-world noise | A seeded simulator replays each plan 500 times with traffic and handoff noise. A fridge buffer makes the planner aim under 60. | The solver stays deterministic, and "what happens on a bad day" gets a measured answer. (Buffer default later set to 10 by measurement, see the README.) |

## Round 3: algorithm, tests and data

| Topic | Decision | Why |
| --- | --- | --- |
| Promise formula | `promised_by = ready_at + direct drive + service + slack`, fixed when the order is placed. | Replaced invented 60/120/240-minute tiers. A promise built from the plan's own route would make every stop on time by definition. |
| Tests | Unit tests on small hand-written matrices. One integration file against real OSRM. | Numbers you can verify by hand, in milliseconds, without Docker. |
| Calibration | `scripts/calibrate.py` compares straight-line with OSRM. Straight-line never runs in the planner. | One measured number justifies OSRM. |
| Settings | `.env` read by pydantic-settings, `.env.example` committed. | One place to change defaults, no database. |
| Construction | Refrigerated first, then earliest promise, then ID. Each order to its cheapest feasible position, scored over the driver's whole day. | Urgent orders get the best slots before the day fills up. Inserting into run 1 delays runs 2 and 3, so only a whole-day simulation prices it right. |
| New runs | A new run at the end of each driver's day is always a candidate, scored like any other. | Originally a fallback only, changed after Round 5: lateness is soft, so a late slot in an existing run always "fit", and a fresh on-time run would never have been compared. |
| Reason codes | `EXCEEDS_ALL_CAPACITY`, `REFRIGERATED_UNREACHABLE`, `NO_SHIFT_FITS`, `NO_ROOM_LEFT`. | Each names the rule that failed, so "assigned or reported with a reason" is testable. |
| Metrics | Total drive = all legs including returns. Average delivery = mean of `delivered − placed_at`. Unassigned reported separately. | `placed_at` is the customer's view of how long it took. |
| Scenarios | Made-up central Houston pharmacy, 3–5 clusters within 12 km, sizes 60/30/10%, 15% fridge, 2/4/8 drivers for 10/50/200 orders, 08:00–16:00 shifts. | Synthetic only, as the brief requires. |

## Round 4: API, search and layout

| Topic | Decision | Why |
| --- | --- | --- |
| Promise vs. ETA | `promised_by` stays fixed. ETAs move with every replan. | Lateness needs a fixed yardstick. |
| Slack | Sweep 15/30/45/60 on 50 orders; default is the smallest with a late rate ≤ 5%. | A default from data is defensible; a guessed one isn't. (Measured: 30.) |
| Overrides | No per-request override. The solver takes a `PlanConfig`; the evaluation builds variants directly. | The evaluation calls Python, not HTTP. |
| Improvement | 2-opt inside a run, relocate across runs and drivers, first improvement kept. Swap deferred. | Fixes the two common greedy leftovers: zig-zag runs and orders in the wrong run. |
| Stopping | Stop on a pass with no improvement, or after 50 passes. | Natural stop plus a safety cap, still deterministic. |
| Results table | Three rows per size: baseline, greedy, greedy + improvement. | Answers "was local search worth it?" with numbers. |
| Validation | Pydantic returns 422 for bad input. | The trust boundary: bad input never reaches the solver. |
| Travel matrix | One OSRM table call per request, seconds rounded up to minutes, `--max-table-size 1000`. | Rounding up makes ETAs err late, never early. OSRM's default 100-location limit would reject 200 orders. |
| Layout | One flat `meridian/` package, one module per README section. | No sub-packages to navigate. |

## Round 5: frontend, tooling and workflow

| Topic | Decision | Why |
| --- | --- | --- |
| Frontend | React + Vite + TypeScript + Tailwind + react-leaflet, built to static files and served by FastAPI. | One `docker compose up`, one URL. Nothing to render server-side. |
| The page | Map plus sidebar, driver colors, numbered stops, fridge and late markers, three-strategy metrics, live replan. Driver timeline only if time allows. (Built later, with an offline button.) | Everything the demo needs to show the algorithm working. |
| Road lines | The API fetches each run's road path after solving. The solver never sees it. | Straight lines through buildings look wrong. |
| Tooling | uv, Python 3.12, ruff, pytest, npm. | Fast and current. |
| Workflow | Claude writes the code; I review and confirm every piece before it's committed. | The brief evaluates judgment and understanding, so the AI Usage section describes this loop honestly. |

## Round 6: readiness review

| Topic | Decision | Why |
| --- | --- | --- |
| Order arrival | Orders arrive through the day (08:00–14:00), ready 10 min after placement. | This is what makes batching and replan matter. |
| Fair metrics | Add Delivered and Drive per delivery. | The baseline drops orders at 200, and raw totals would flatter it for delivering less. |
| Offline planning | `/plan` sees the whole day up front, stated as an assumption. Rolling evaluation is a next step. | The standard offline benchmark. Saying so first shows judgment. (Measured later, see below.) |
| Replan inputs | `orders` is the full day's list. 422 if a new order is placed after `now`. Replan always uses the full strategy. | Whole-day metrics need every order. An order can't be new before it exists. |
| Input caps | At most 500 orders and 50 drivers per request. | Construction is O(n³); one large POST could stall the server. |
| Runtime chart | Measure 400 orders; if one run takes over a minute, stop the chart at 300. | (Measured: 227 s, so it stops at 300.) |
| CI | Ruff and unit tests on every push. | About 15 lines, and reviewers see a green check. |
| Worked example | The 2-run, 5-stop day is the README's hand trace and an exact test. | One example serves the design, the README, a test and the interview. |

## After the build: the cut features

The driver timeline, the rolling evaluation and the offline driver were cut for time, then built afterwards.

| Topic | Decision | Why |
| --- | --- | --- |
| Replan freeze | A run is frozen once its loading has begun, not once it has left. | Found by the rolling evaluation: re-planning a run being loaded restarted its loading, and with orders arriving faster than a run loads, runs rarely left (one 200-order day delivered 76 orders). |
| Driver offline | `offline` driver IDs in `/replan`. The driver finishes the run they're loading or driving and gets no new run; their other orders are re-planned. At least one driver stays on shift. | Keeps the frozen-run rule intact and the medicine moving. Turning back mid-run would need items returned to the pharmacy and a fresh fridge window, which the model doesn't have. |
| Rolling evaluation | Replay each scenario with a replan at every `placed_at`, compared with one offline `/plan`; report late minutes too. | Measures the offline assumption. (Measured: rolling is less late and drives more at 200 orders, so the offline search leaves lateness on the table.) |
| Driver timeline | Plain divs in the sidebar, one row per driver; bars start at departure, so loading isn't drawn. | No new dependency and no API change: every time it needs is already in the response. |
