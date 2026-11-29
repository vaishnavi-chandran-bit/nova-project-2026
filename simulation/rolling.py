"""Rolling (time-based) dispatch simulation: a discrete-event model of a shift.

* Emergencies arrive as a Poisson process.
* On every arrival, and every time a unit becomes free, pending calls are
  (re)allocated with the chosen strategy.
* A dispatched unit is busy for: travel there + time on scene + travel back,
  then becomes available again at its home base.

All strategies face the *same* pre-generated scenario, so the comparison is paired.

Usage:  python -m simulation.rolling [--reps 30] [--horizon 480] [--seed 1]
"""
import argparse
import heapq
import random
import statistics
from dataclasses import dataclass

import numpy as np

from core.allocator import fcfs_allocate, greedy_allocate, optimal_allocate
from core.analyzer import analyze_severity, required_resources
from core.models import Emergency, EmergencyType, Resource, ResourceType
from core.resources import ResourceManager
from core.traffic import rush_hour_profile
from simulation.city import apply_rush_hour, build_demo_city

STRATEGIES = {"fcfs": fcfs_allocate, "greedy": greedy_allocate, "optimal": optimal_allocate}
DEFAULT_FLEET = {ResourceType.AMBULANCE: 6, ResourceType.FIRE_TRUCK: 4, ResourceType.POLICE: 4}
SEVERE = 7.0          # severity at/above which a call counts as "severe"
SLA_MINUTES = 15.0    # target first-unit response time for severe calls

_TRAFFIC, _FREE, _ARRIVAL = -1, 0, 1   # event kinds; traffic updates, then releases, then arrivals
TRAFFIC_UPDATE_MINUTES = 10


@dataclass
class Spec:
    """Strategy-independent description of one future emergency."""
    id: int
    time: float
    type: EmergencyType
    location: int
    victims: int
    severity: float
    requirements: dict
    service: float        # minutes on scene (same for every unit sent)


def generate_scenario(rng, graph, rate_per_hour, horizon, fleet=None):
    """Return (specs, units); units = [(type, home_node)]."""
    fleet = fleet or DEFAULT_FLEET
    nodes = graph.nodes
    units = [(t, rng.choice(nodes)) for t, n in fleet.items() for _ in range(n)]

    etypes = list(EmergencyType)
    weights = [0.40, 0.25, 0.15, 0.20]                      # medical, accident, fire, crime
    phrases = ["", "", "", "minor", "unconscious", "trapped", "not breathing", "bleeding"]
    specs, t = [], 0.0
    while True:
        t += rng.expovariate(rate_per_hour / 60.0)
        if t > horizon:
            break
        etype = rng.choices(etypes, weights)[0]
        victims = rng.choices(range(6), [3, 3, 2, 1, 1, 1])[0]
        sev = analyze_severity(etype, victims, rng.choice(phrases))
        specs.append(Spec(len(specs) + 1, t, etype, rng.choice(nodes), victims, sev,
                          required_resources(etype, victims),
                          rng.uniform(10, 25) + 2 * sev))
    return specs, units


def simulate(specs, units, graph, strategy, horizon, return_log=False, traffic=None):
    """Run one shift with `strategy`; returns metrics (and a dispatch log).

    `traffic` is an optional TrafficProfile. Road times are refreshed every
    TRAFFIC_UPDATE_MINUTES; a trip's duration is fixed by the conditions at dispatch time.
    The profile resets the graph's traffic at the start and clears it at the end.
    """
    alloc = STRATEGIES[strategy]
    resources = [Resource(i + 1, t, loc) for i, (t, loc) in enumerate(units)]
    fleet = ResourceManager(resources)
    spec_by_id = {s.id: s for s in specs}

    events, seq = [], 0
    def push(time, kind, payload):
        nonlocal seq
        heapq.heappush(events, (time, kind, seq, payload))
        seq += 1
    for s in specs:
        push(s.time, _ARRIVAL, s.id)
    if traffic is not None:
        graph.clear_traffic()
        for minute in range(0, int(horizon) + 1, TRAFFIC_UPDATE_MINUTES):
            push(float(minute), _TRAFFIC, None)

    pending, rec, log = {}, {}, []
    busy_minutes, max_queue = 0.0, 0

    def dispatch(now):
        nonlocal busy_minutes
        queue = [e for e in pending.values() if e.requirements]
        if not queue or not fleet.available():
            return
        result = alloc(queue, resources, graph, now)
        for a in result.assignments:
            r, e, spec = fleet.get(a.resource_id), pending[a.emergency_id], spec_by_id[a.emergency_id]
            fleet.dispatch(r.id)              # raises if the unit is already busy
            e.requirements[a.resource_type] -= 1
            if e.requirements[a.resource_type] == 0:
                del e.requirements[a.resource_type]
            if not e.requirements:
                del pending[e.id]
            arrive = now + a.eta
            free_at = arrive + spec.service + a.eta
            push(free_at, _FREE, r.id)
            busy_minutes += max(0.0, min(free_at, horizon) - min(now, horizon))
            d = rec[e.id]
            d["first_dispatch"] = min(d["first_dispatch"], now)
            d["first_arrival"] = min(d["first_arrival"], arrive)
            d["last_arrival"] = max(d["last_arrival"], arrive)
            d["assigned"] += 1
            log.append({"time": now, "emergency": e.id, "resource": r.id,
                        "eta": a.eta, "free_at": free_at})

    while events:
        now, kind, _, payload = heapq.heappop(events)
        if kind == _TRAFFIC:
            traffic.apply(graph, now)
        elif kind == _FREE:
            fleet.release(payload)
        else:
            s = spec_by_id[payload]
            pending[s.id] = Emergency(s.id, s.type, s.location, s.severity,
                                      dict(s.requirements), s.time, s.victims)
            rec[s.id] = {"reported": s.time, "severity": s.severity, "first_dispatch": np.inf,
                         "first_arrival": np.inf, "last_arrival": -np.inf, "assigned": 0}
        dispatch(now)
        max_queue = max(max_queue, len(pending))

    if traffic is not None:
        graph.clear_traffic()
    resp = [d["first_arrival"] - d["reported"] for d in rec.values()]

    def phase_mean(name):
        vals = [d["first_arrival"] - d["reported"] for d in rec.values()
                if traffic is not None and traffic.phase(d["reported"]) == name]
        return float(np.mean(vals)) if vals else float("nan")
    sev_resp = [d["first_arrival"] - d["reported"] for d in rec.values() if d["severity"] >= SEVERE]
    metrics = {
        "emergencies": len(rec),
        "mean_response": float(np.mean(resp)) if resp else 0.0,
        "p90_response": float(np.percentile(resp, 90)) if resp else 0.0,
        "severe_response": float(np.mean(sev_resp)) if sev_resp else float("nan"),
        "severe_sla": float(np.mean([x <= SLA_MINUTES for x in sev_resp])) if sev_resp else float("nan"),
        "mean_wait": float(np.mean([d["first_dispatch"] - d["reported"] for d in rec.values()])) if rec else 0.0,
        "mean_staffed": float(np.mean([d["last_arrival"] - d["reported"] for d in rec.values()])) if rec else 0.0,
        "max_queue": max_queue,
        "utilization": busy_minutes / (len(resources) * horizon) if resources else 0.0,
        "pre_response": phase_mean("pre"),
        "peak_response": phase_mean("peak"),
        "post_response": phase_mean("post"),
    }
    return (metrics, log) if return_log else metrics


def run(reps=30, horizon=480.0, seed=1, rates=(4, 6, 8), fleet=None, rush=False, ramp=False):
    graph = build_demo_city()
    if rush:
        apply_rush_hour(graph)
    for rate in rates:
        agg = {name: [] for name in STRATEGIES}
        for rep in range(reps):
            rng = random.Random(f"{seed}-{rate}-{rep}")
            specs, units = generate_scenario(rng, graph, rate, horizon, fleet)
            profile = rush_hour_profile(graph, seed=rep) if ramp else None
            for name in STRATEGIES:
                agg[name].append(simulate(specs, units, graph, name, horizon, traffic=profile))

        def mean(name, key):
            vals = [m[key] for m in agg[name] if m[key] == m[key]]       # drop NaN
            return statistics.mean(vals) if vals else float("nan")

        print(f"\n=== {rate} emergencies/hour, {horizon / 60:.0f}h shift, {reps} replications"
              f"{', static rush-hour traffic' if rush else ''}{', ramping rush hour' if ramp else ''} ===")
        print(f"{'strategy':<9}{'resp(min)':>10}{'p90':>8}{'severe':>8}{'SLA<=15':>9}"
              f"{'wait':>8}{'maxQ':>7}{'util':>7}")
        for name in STRATEGIES:
            print(f"{name:<9}{mean(name, 'mean_response'):>10.2f}{mean(name, 'p90_response'):>8.2f}"
                  f"{mean(name, 'severe_response'):>8.2f}{100 * mean(name, 'severe_sla'):>8.1f}%"
                  f"{mean(name, 'mean_wait'):>8.2f}{mean(name, 'max_queue'):>7.1f}"
                  f"{100 * mean(name, 'utilization'):>6.1f}%")
        if ramp:
            print(f"{'':<9}{'pre-rush':>9}{'peak':>8}{'post-rush':>11}   mean response by when the call was reported")
            for name in STRATEGIES:
                print(f"{name:<9}{mean(name, 'pre_response'):>9.2f}{mean(name, 'peak_response'):>8.2f}"
                      f"{mean(name, 'post_response'):>11.2f}")
        diffs = [g["mean_response"] - o["mean_response"]
                 for o, g in zip(agg["optimal"], agg["greedy"])]
        better, worse = sum(d > 1e-9 for d in diffs), sum(d < -1e-9 for d in diffs)
        f_, g_, o_ = (mean(n, "severe_response") for n in ("fcfs", "greedy", "optimal"))
        print(f"severe-call response vs FCFS: priority-greedy {100 * (f_ - g_) / f_:+.1f}%, "
              f"optimal {100 * (f_ - o_) / f_:+.1f}%  (positive = faster)")
        print(f"optimal vs greedy on mean response: better {better}, tied {reps - better - worse}, worse {worse}")
    return agg


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--horizon", type=float, default=480.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rush", action="store_true", help="static congestion on ~30%% of roads")
    ap.add_argument("--ramp", action="store_true", help="rush hour that ramps up, peaks, then eases off")
    a = ap.parse_args()
    run(a.reps, a.horizon, a.seed, rush=a.rush, ramp=a.ramp)
