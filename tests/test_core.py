import random

from core.allocator import greedy_allocate, optimal_allocate
from core.analyzer import analyze_severity, required_resources
from core.conflicts import detect_conflicts
from core.graph import CityGraph
from core.metrics import compute_metrics
from core.models import Emergency, EmergencyType, Resource, ResourceType
from core.priority import priority_score, rank_emergencies
from simulation.city import build_demo_city
from simulation.run import make_scenario

A, F, P = ResourceType.AMBULANCE, ResourceType.FIRE_TRUCK, ResourceType.POLICE


def line_graph():
    g = CityGraph()
    g.add_edge(0, 1, 1)
    g.add_edge(1, 2, 1)
    g.add_edge(2, 3, 1.5)
    return g


def test_severity_and_requirements():
    assert analyze_severity("medical", 0, "patient not breathing") > analyze_severity("medical", 0, "minor cut")
    assert analyze_severity("fire", 5, "explosion, trapped, spreading") == 10.0
    assert required_resources("accident", 4) == {A: 2, P: 1, F: 1}
    assert required_resources("crime", 0) == {P: 1}


def test_aging_prevents_starvation():
    old_low = Emergency(1, EmergencyType.MEDICAL, 0, 4.0, {A: 1}, reported_at=0)
    new_high = Emergency(2, EmergencyType.MEDICAL, 0, 6.0, {A: 1}, reported_at=60)
    assert rank_emergencies([old_low, new_high], now=60)[0].id == 1   # 4*(1+3)=16 > 6
    assert priority_score(5, 0) == 5


def test_optimal_beats_greedy_when_greedy_steals_the_only_close_unit():
    g = line_graph()
    es = [Emergency(1, EmergencyType.MEDICAL, 2, 5.0, {A: 1}),
          Emergency(2, EmergencyType.MEDICAL, 0, 5.0, {A: 1})]
    rs = [Resource(1, A, 1), Resource(2, A, 3)]
    mg = compute_metrics(greedy_allocate(es, rs, g), es, 2)
    mo = compute_metrics(optimal_allocate(es, rs, g), es, 2)
    assert mo["objective_cost"] < mg["objective_cost"]


def test_shortage_sacrifices_lowest_priority_and_reports_conflict():
    g = line_graph()
    es = [Emergency(1, EmergencyType.FIRE, 1, 9.0, {F: 1}),
          Emergency(2, EmergencyType.FIRE, 1, 3.0, {F: 1})]
    rs = [Resource(1, F, 0)]
    res = optimal_allocate(es, rs, g)
    assert [a.emergency_id for a in res.assignments] == [1]
    assert res.unserved == [(2, F)]
    kinds = {c.kind for c in detect_conflicts(es, rs, res, g)}
    assert "shortage" in kinds and "contested_unit" in kinds


def test_partial_fulfilment_detected():
    g = line_graph()
    es = [Emergency(1, EmergencyType.ACCIDENT, 1, 8.0, {A: 1, P: 1})]
    rs = [Resource(1, A, 0)]
    res = optimal_allocate(es, rs, g)
    assert any(c.kind == "partial_fulfilment" for c in detect_conflicts(es, rs, res, g))


def test_unavailable_units_never_assigned():
    g = line_graph()
    es = [Emergency(1, EmergencyType.MEDICAL, 1, 5.0, {A: 1})]
    rs = [Resource(1, A, 1, available=False)]
    for fn in (greedy_allocate, optimal_allocate):
        assert fn(es, rs, g).assignments == []


def test_optimal_never_worse_than_greedy_on_random_scenarios():
    rng, city = random.Random(7), build_demo_city()
    for _ in range(100):
        es, rs = make_scenario(rng, len(city.nodes))
        g = compute_metrics(greedy_allocate(es, rs, city), es, len(rs))
        o = compute_metrics(optimal_allocate(es, rs, city), es, len(rs))
        assert o["objective_cost"] <= g["objective_cost"] + 1e-6
