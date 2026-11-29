# NOVA: Emergency Resource Allocation System

NOVA recommends how limited emergency resources (ambulances, fire trucks, police)
should be assigned across simultaneous emergencies, using urgency, distance,
availability and resource requirements.

**Stack:** Python · FastAPI · SQLite (SQL) · Dijkstra · Hungarian algorithm · pytest

## Quick start

You need **Python 3.10 or newer** (tested on 3.12) and an internet connection the first time, to install packages.

| System | Command (from inside the `nova` folder) |
|---|---|
| Windows | double-click `run.bat`, or run `run.bat` in a terminal |
| macOS / Linux | `bash run.sh` |
| Any (packages already installed) | `python run.py` |

The first run creates a private `.venv`, installs the packages, starts the server, loads a demo scenario and
opens the dashboard at **http://127.0.0.1:8000/**. Press Ctrl+C in the terminal to stop.

Useful options (pass them after the command, e.g. `run.bat --port 9000` or `python run.py --fresh`):
`--port N`, `--no-browser`, `--no-seed` (start empty), `--fresh` (delete the old database),
`--ml` (use the ML severity model; needs `pip install -r requirements-ml.txt`), `--test` (run the tests;
needs `pip install -r requirements-dev.txt`).

**In VS Code:** open the `nova` folder, press F5 and pick *NOVA: run server and dashboard*
(other entries run the tests and the shift simulation).

**Troubleshooting**
- *"Python is required" / command not found:* install Python from python.org and tick **Add Python to PATH**.
- *"Port 8000 is already in use":* run with `--port 8001`, or close the other program.
- *Dashboard shows "API offline":* the server stopped; look at the terminal for the error and restart.
- *Want a clean slate:* `python run.py --fresh --no-seed`, or press **Reset** in the dashboard.

## Project map
```
nova/
├── run.py, run.bat, run.sh      one-command launcher
├── app/main.py                  FastAPI backend (REST API + serves the dashboard)
├── dashboard/                   HTML, CSS, JS command-center UI (no build step)
├── core/                        the engine: analyzer, priority, allocator, graph/routing,
│                                traffic, conflicts, metrics, resources, optional ML model
├── db/                          SQLite schema and access
├── simulation/                  demo city, one-shot and rolling-shift simulations, benchmarks,
│                                synthetic data and model training
├── tests/                       57 automated tests
├── scripts/demo.sh              curl walkthrough of the API
└── requirements*.txt            runtime / dev / optional-ML dependencies
```

## Architecture
```mermaid
flowchart LR
    C["curl / Swagger UI"] --> API["FastAPI<br/>app/main.py"]
    D["Dashboard<br/>dashboard/ (HTML, CSS, JS)"] --> API
    API --> EA["Emergency Analyzer<br/>rules or optional ML"]
    API --> AE["Allocation Engine<br/>FCFS / greedy / Hungarian"]
    API --> RO["Route Optimizer<br/>Dijkstra + A* + traffic"]
    API --> DB[("SQLite<br/>resources, emergencies,<br/>assignments")]
    AE --> PE["Priority Engine<br/>severity x aging"]
    AE --> RO
    AE --> CD["Conflict Detector"]
    AE --> PA["Performance Analyzer"]
    SIM["simulation/<br/>one-shot, rolling shift,<br/>routing benchmark"] --> AE
    SIM --> RM["Resource Manager<br/>unit state"]
    SIM --> RO
```
The API keeps unit and emergency state in SQLite; the shift simulation keeps the same state in
memory through `ResourceManager`. Both call the same allocation, routing, conflict and metrics code.

| Module | File | Technique |
|---|---|---|
| Emergency Analyzer | `core/analyzer.py`, `core/severity_model.py` | rule-based severity + resource requirements; optional ML severity model (rules are the fallback) |
| Priority Engine | `core/priority.py` | severity x aging (prevents starvation) |
| Resource Manager | `core/resources.py` | unit state tracking |
| Route Optimizer | `core/graph.py` | Dijkstra (cached, for allocation) + A* point-to-point, per-road traffic multipliers |
| Allocation Engine | `core/allocator.py` | greedy baseline vs Hungarian (O(n^3)) |
| Conflict Detector | `core/conflicts.py` | shortage, partial fulfilment, contested unit, late response |
| Performance Analyzer | `core/metrics.py` | ETA, service rate, utilization, objective cost |

**Allocation model.** Each required unit becomes a *slot*. The solver minimises
`sum(priority x ETA)` over served slots plus a fixed penalty (scaled by priority)
for each unserved slot, so when units run out, the lowest-priority calls are
sacrificed first. Dummy "unserved" rows in the cost matrix let the Hungarian
algorithm leave slots empty.

## All commands
```bash
python run.py                        # server + dashboard (see Quick start)
uvicorn app.main:app --reload        # alternative: run the API directly; docs at /docs
pip install -r requirements-dev.txt  # needed for the tests
pytest                               # 57 tests
python -m simulation.run             # one-shot greedy vs optimal comparison
python -m simulation.rolling         # time-based shift simulation (FCFS vs greedy vs optimal)
python -m simulation.rolling --rush  # same, with static rush-hour congestion
python -m simulation.rolling --ramp  # same, with a rush hour that ramps up, peaks and eases off
python -m simulation.bench_routing   # A* vs Dijkstra benchmark
pip install -r requirements-ml.txt   # optional
python -m simulation.train_severity  # train + evaluate the ML severity model
NOVA_SEVERITY_MODEL=models/severity.joblib uvicorn app.main:app   # serve with the ML model
```

## Dashboard
Start with `python run.py` (or `run.bat` / `run.sh`) and open http://127.0.0.1:8000/. A static single-page app (`dashboard/index.html`, `style.css`, `app.js`: no framework, no build step,
no CDN) served by the same FastAPI process, so there is nothing else to install or configure.

| Feature | Where |
|---|---|
| Emergency monitoring | Emergency list sorted by severity, with waiting time, outstanding unit requirements and a Resolve button |
| Severity indicators | Critical / High / Moderate / Low badges (text label + colour), pulsing marker for waiting critical calls |
| Resource tracking | Unit list, availability KPIs, fleet-by-type bars |
| Interactive 8x8 grid | Emergencies, units and routes on the map; click a road to cycle its traffic (x1, x2, x4, x8); *Simulate rush hour* / *Clear traffic* buttons; click an intersection to fill the location in the forms |
| Greedy vs optimal | **Compare strategies** runs both on the current pending calls *without dispatching*, shows a metric table, each plan's assignments and conflicts, and can preview either plan's routes on the map; **Dispatch** buttons then commit one |
| Performance analytics | ETA per assignment, emergencies by status, fleet utilization by type, KPI cards |

**Try it:** click *Load demo scenario*, then *Compare strategies*, flip between the two route previews,
then *Dispatch (Optimal)*. Jam a road and watch active routes and ETAs change. *Reset* wipes the data.
Greedy and optimal often produce the same plan when units are plentiful; they diverge when several
emergencies compete for the same nearby unit.

Backend endpoints added for the dashboard: `GET /city`, `POST /compare` (dry run), `GET /assignments`,
`POST /demo/scenario`, `POST /reset`. The dashboard builds all DOM with `textContent` (never `innerHTML`),
so text typed into an emergency description cannot inject markup. `/reset` and `/demo/scenario` delete
data, so they are meant for local demos, not a shared deployment.

## 60-second demo
```bash
rm -f nova.db && uvicorn app.main:app      # terminal 1
bash scripts/demo.sh                       # terminal 2 (needs curl)
```
The script registers a small fleet, reports three simultaneous emergencies, runs the optimal
allocation (the output shows a shortage, a partially served call and a contested unit), then jams
two roads and shows A* rerouting. Interactive docs: http://127.0.0.1:8000/docs

## API
| Method | Path | Purpose |
|---|---|---|
| POST/GET | `/resources` | register / list units |
| POST/GET | `/emergencies` | report (auto-scored) / list |
| POST | `/emergencies/{id}/resolve` | resolve and free units |
| POST | `/allocate?strategy=optimal\|greedy` | run allocation, persist, return conflicts + metrics |
| GET | `/route?src=&dst=&algo=astar\|dijkstra` | best route, minutes, path, nodes expanded |
| POST | `/traffic/rush-hour?fraction=&seed=` | replace traffic with a reproducible peak rush hour (2-4x on a random subset of roads) |
| POST/DELETE | `/traffic` | congest a road (multiplier 1-10) / clear all traffic; affects `/route` and `/allocate` ETAs |
| GET | `/city` | road network (nodes, edges, congestion) for the map |
| POST | `/compare` | dry-run greedy vs optimal on pending calls; changes nothing |
| GET | `/assignments` | active assignments with current best path |
| POST | `/demo/scenario?seed=&emergencies=&units=` | wipe data and load a reproducible scenario |
| POST | `/reset` | delete all data and clear traffic |
| GET | `/metrics` | aggregate performance |

Locations are node ids (0-63) of the demo 8x8 city grid.

## Simulation results (500 random scenarios, 6 emergencies each)
| Fleet | Avg ETA greedy | Avg ETA optimal | Improvement |
|---|---|---|---|
| 12 units (scarce) | 7.71 min | 6.82 min | 11.5% |
| 24 units | 5.73 min | 5.27 min | 8.1% |

Optimal is never worse than greedy on the objective (asserted over random scenarios in tests).

## Rolling shift simulation (`simulation/rolling.py`)
Discrete-event model: Poisson arrivals, re-allocation on every arrival and every
time a unit frees up, units busy for travel + time on scene + return to base.
All strategies replay the *same* pre-generated scenario (paired comparison).
8-hour shift, 14 units (6 ambulance, 4 fire, 4 police), 30 replications per load, 8x8 city.

| Load | Strategy | Avg response | p90 | Severe-call response | Severe within 15 min |
|---|---|---|---|---|---|
| 6/hr | FCFS | 15.72 | 37.85 | 14.02 | 73.8% |
| 6/hr | Priority-greedy | 16.33 | 39.10 | 12.64 | 75.6% |
| 6/hr | **Optimal** | 15.72 | 36.92 | **12.24** | **76.1%** |
| 8/hr | FCFS | 38.91 | 113.49 | 33.67 | 55.1% |
| 8/hr | Priority-greedy | 42.75 | 122.08 | 29.17 | 56.8% |
| 8/hr | **Optimal** | 38.63 | 107.67 | **27.30** | **57.5%** |

(minutes unless stated; at 4/hr the fleet is rarely contended and all strategies are within ~2%.)

**Findings**
- Under light load nothing matters: units are free, so every strategy sends the nearest one.
- Under heavy load, priority-greedy gets severe calls out faster than FCFS (-13% at 8/hr) but
  *worsens* overall and tail response (it greedily grabs the nearest unit for the top call and
  leaves distant units for everyone else).
- The Hungarian solver avoids that trade-off: severe calls are ~19% faster than FCFS while average
  and p90 response are no worse (p90 about 5% better), and it beat greedy on mean response in 27 of 30
  replications at 8/hr.

## Routing: A* vs Dijkstra (`simulation/bench_routing.py`)
A* uses `h(n) = scale x straight-line distance`, where `scale` is the smallest minutes-per-distance
over all roads *under current traffic*. That heuristic never overestimates and is consistent, so A*
returns the same optimal route as Dijkstra (asserted in tests and in the benchmark).

40x40 grid (1,600 nodes), 300 random origin/destination pairs:

| Condition | Nodes expanded: Dijkstra | A* | Fewer | Speedup |
|---|---|---|---|---|
| Free flow | 791 | 491 | 38% | 1.3x |
| Rush hour (30% of roads x1.5-3) | 787 | 527 | 33% | 1.7x |

The gain is moderate because the heuristic must stay safe: it is anchored to the fastest road in the
city, which is much faster than the average road. Timings depend on hardware; node counts do not.

**Effect of congestion on dispatch** (`--rush`, 8/hr): average response rises from 38.6 to 49.6 min
for the optimal strategy, yet it still serves severe calls 19.8% faster than FCFS.

## ML severity model (optional)
`SeverityModel` (`core/severity_model.py`) is a gradient-boosting regressor over
`[call type | victims | 1-2-gram bag of words of the description]`. If `NOVA_SEVERITY_MODEL`
points to a saved model, `POST /emergencies` uses it (`"severity_source": "ml"`, clamped to 1-10);
if it is missing, fails to load, or errors at runtime, NOVA silently falls back to the rule-based
scorer (`"severity_source": "rules"`). The core system has no scikit-learn dependency.

**Evaluation caveat: the data is synthetic.** `simulation/synth_data.py` generates calls from a hidden
process (phrase weights, non-linear victim effect, two interaction terms, label noise) that differs
from the rules. These numbers show the pipeline works; they say nothing about real-world accuracy,
which needs real labelled calls.

4,800 training calls, 1,200 unseen test calls:

| Test set | Scorer | MAE | Rank corr. (Spearman) | Severe-call F1 |
|---|---|---|---|---|
| Held-out | Rule-based | 1.31 | 0.651 | 0.748 |
| Held-out | **ML** | **0.57** | **0.954** | **0.921** |
| Paraphrased wording | Rule-based | 1.75 | 0.422 | 0.595 |
| Paraphrased wording | ML | 1.38 | 0.610 | 0.684 |

Label noise alone limits MAE to roughly 0.5, so the ML model is near the ceiling on familiar
wording. On the *paraphrased* set (known phrases rewritten with unseen words, e.g. "heart has
stopped") both scorers degrade sharply: a bag-of-words model cannot generalise to vocabulary it
never saw. That brittleness is the main reason the rule-based fallback stays, and the obvious
next step is text embeddings or a fine-tuned language model trained on real call transcripts.
Models are saved with joblib (pickle): only load files you trained yourself.

## Time-varying traffic (`core/traffic.py`, `python -m simulation.rolling --ramp`)
A `TrafficProfile` gives each congested road a peak multiplier and interpolates an intensity
timeline over the shift (default: free flow until minute 60, ramp to full congestion by 150, hold
until 300, ease off by 390). The shift simulation refreshes road times every 10 minutes; a trip's
duration is fixed by the conditions at the moment of dispatch. About 30% of roads are congested
(2-4x at peak), the profile differs per replication, and all strategies see the same profile.

Mean first-unit response in minutes, by *when the call was reported* (30 replications, 8-hour shift):

| Load | Strategy | Pre-rush | Peak | Post-rush | Severe calls vs FCFS |
|---|---|---|---|---|---|
| 6/hr | FCFS | 6.67 | 20.04 | 29.90 | baseline |
| 6/hr | Priority-greedy | 6.61 | 22.95 | 32.65 | +6.6% faster |
| 6/hr | **Optimal** | 6.61 | **19.87** | **28.77** | **+14.9% faster** |
| 8/hr | FCFS | 7.28 | 45.06 | 79.66 | baseline |
| 8/hr | Priority-greedy | 7.49 | 55.26 | 79.56 | +11.7% faster |
| 8/hr | **Optimal** | 7.40 | **47.96** | **69.17** | **+20.6% faster** |

**Findings**
- Congestion hurts most *after* it ends: calls reported post-rush wait longest, because the backlog built up
  during the peak is still being worked through (4.5x the pre-rush response at 6/hr). Effects of a traffic
  spike outlast the spike.
- The optimal solver clears that backlog fastest (post-rush response 13% lower than FCFS at 8/hr) and beat
  greedy on mean response in 24 of 30 replications at 6/hr and 30 of 30 at 8/hr.
- Priority-greedy again helps severe calls but is worse for everyone else during the peak.
- At 4/hr the fleet is rarely contended and the strategies are within ~2% of each other.
- At 8/hr the fleet is already near saturation even without congestion, so treat that row as a stress test.

## Known limitations / next steps
- Dispatch decisions are final (no re-routing of a unit already en route to a lower-priority call).
- Units always return to a fixed home base; no repositioning or relief logic.
- A trip's duration is fixed at dispatch time even if traffic changes en route; the API applies static traffic only (the ramping profile is a simulation feature).
- Static travel times; traffic multipliers and A* are natural extensions.
- Severity is rule-based; the ML classifier can plug into `analyze_severity`.
