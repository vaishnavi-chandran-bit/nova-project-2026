import random
from collections import defaultdict

import pytest

from core.allocator import fcfs_allocate, greedy_allocate
from core.graph import CityGraph
from core.models import Emergency, EmergencyType, Resource, ResourceType
from simulation.city import build_demo_city
from simulation.rolling import STRATEGIES, generate_scenario, simulate

HORIZON = 240.0
A = ResourceType.AMBULANCE


@pytest.fixture(scope="module")
def city():
    return build_demo_city()


def scenario(city, rate=8, seed=3):
    return generate_scenario(random.Random(seed), city, rate, HORIZON)


def test_scenario_is_deterministic(city):
    a, ua = scenario(city)
    b, ub = scenario(city)
    assert [(s.time, s.location, s.severity) for s in a] == [(s.time, s.location, s.severity) for s in b]
    assert ua == ub


@pytest.mark.parametrize("strategy", list(STRATEGIES))
def test_simulation_invariants(city, strategy):
    specs, units = scenario(city)
    m, log = simulate(specs, units, city, strategy, HORIZON, return_log=True)

    # every required unit of every emergency is eventually dispatched
    sent = defaultdict(int)
    for d in log:
        sent[d["emergency"]] += 1
    for s in specs:
        assert sent[s.id] == sum(s.requirements.values())

    # nothing dispatched before it was reported
    reported = {s.id: s.time for s in specs}
    assert all(d["time"] >= reported[d["emergency"]] - 1e-9 for d in log)

    # a unit is never booked twice at the same time
    by_unit = defaultdict(list)
    for d in log:
        by_unit[d["resource"]].append((d["time"], d["free_at"]))
    for intervals in by_unit.values():
        intervals.sort()
        for (_, end), (start, _) in zip(intervals, intervals[1:]):
            assert start >= end - 1e-9

    assert 0.0 <= m["utilization"] <= 1.0
    assert m["mean_response"] >= 0 and m["emergencies"] == len(specs)


def test_strategies_see_identical_demand(city):
    specs, units = scenario(city)
    counts = {n: simulate(specs, units, city, n, HORIZON)["emergencies"] for n in STRATEGIES}
    assert len(set(counts.values())) == 1


def test_idle_system_responds_in_travel_time():
    """One call, one free unit: response time equals the shortest-path ETA."""
    g = CityGraph()
    g.add_edge(0, 1, 4.0)
    from simulation.rolling import Spec
    spec = Spec(1, 10.0, EmergencyType.MEDICAL, 1, 0, 5.0, {A: 1}, 20.0)
    m = simulate([spec], [(A, 0)], g, "optimal", 60.0)
    assert m["mean_response"] == pytest.approx(4.0)
    assert m["mean_wait"] == pytest.approx(0.0)


def test_fcfs_serves_older_call_first_but_priority_does_not():
    g = CityGraph()
    g.add_edge(0, 1, 1.0)
    old_mild = Emergency(1, EmergencyType.MEDICAL, 1, 4.0, {A: 1}, reported_at=0.0)
    new_severe = Emergency(2, EmergencyType.MEDICAL, 1, 9.0, {A: 1}, reported_at=1.0)
    units = [Resource(1, A, 0)]
    assert fcfs_allocate([old_mild, new_severe], units, g, now=1.0).assignments[0].emergency_id == 1
    assert greedy_allocate([old_mild, new_severe], units, g, now=1.0).assignments[0].emergency_id == 2
