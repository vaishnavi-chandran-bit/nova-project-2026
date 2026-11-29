import random
from collections import defaultdict

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core.graph import CityGraph
from core.traffic import TrafficProfile, rush_hour_profile
from simulation.city import build_demo_city
from simulation.rolling import generate_scenario, simulate

TIMELINE = [(0, 0.0), (10, 0.0), (20, 1.0), (30, 1.0), (40, 0.0)]


def test_intensity_interpolates_and_clamps():
    p = TrafficProfile({(0, 1): 3.0}, TIMELINE)
    assert [p.intensity(t) for t in (-5, 5, 15, 25, 35, 100)] == [0.0, 0.0, 0.5, 1.0, 0.5, 0.0]
    assert TrafficProfile({}, []).intensity(5) == 0.0


def test_phases_distinguish_before_and_after_the_rush():
    p = TrafficProfile({}, TIMELINE)
    assert [p.phase(t) for t in (5, 15, 25, 35, 45)] == ["pre", "ramp", "peak", "ramp", "post"]


def test_apply_sets_time_dependent_multipliers():
    g = CityGraph()
    g.add_edge(0, 1, 2.0)
    p = TrafficProfile({(0, 1): 3.0}, TIMELINE)
    for t, expected in ((5, 1.0), (15, 2.0), (25, 3.0), (45, 1.0)):
        p.apply(g, t)
        assert g.edges()[0]["multiplier"] == pytest.approx(expected)
        assert g.travel_time(0, 1) == pytest.approx(2.0 * expected)    # caches refreshed


def test_set_traffic_many_validates_before_changing_anything():
    g = CityGraph()
    g.add_edge(0, 1, 1.0)
    with pytest.raises(ValueError):
        g.set_traffic_many([(0, 1, 2.0), (5, 6, 2.0)])      # second road does not exist
    assert g.edges()[0]["multiplier"] == 1.0
    with pytest.raises(ValueError):
        g.set_traffic_many([(0, 1, 0.5)])


def test_rush_hour_profile_is_deterministic_and_bounded():
    g = build_demo_city()
    a, b = rush_hour_profile(g, seed=4), rush_hour_profile(g, seed=4)
    assert a.peaks == b.peaks and a.peaks != rush_hour_profile(g, seed=5).peaks
    assert 0 < len(a.peaks) < len(g.edges())
    assert all(2.0 <= m <= 4.0 for m in a.peaks.values())


def test_simulation_with_a_profile_keeps_invariants_and_cleans_up():
    g = build_demo_city()
    specs, units = generate_scenario(random.Random(3), g, 8, 240.0)
    profile = rush_hour_profile(g, seed=1, ramp_up=(30, 80), ramp_down=(150, 200))
    for strategy in ("fcfs", "greedy", "optimal"):
        m, log = simulate(specs, units, g, strategy, 240.0, return_log=True, traffic=profile)
        sent = defaultdict(int)
        for d in log:
            sent[d["emergency"]] += 1
        assert all(sent[s.id] == sum(s.requirements.values()) for s in specs)
        by_unit = defaultdict(list)
        for d in log:
            by_unit[d["resource"]].append((d["time"], d["free_at"]))
        for iv in by_unit.values():
            iv.sort()
            assert all(b[0] >= a[1] - 1e-9 for a, b in zip(iv, iv[1:]))
        assert all(e["multiplier"] == 1.0 for e in g.edges())          # graph left clean
        assert m["pre_response"] == m["pre_response"]                 # a pre-rush phase exists (not NaN)


def test_congestion_does_not_speed_up_responses_on_average():
    g = build_demo_city()
    free, jam = [], []
    for seed in range(6):
        specs, units = generate_scenario(random.Random(seed), g, 8, 300.0)
        profile = rush_hour_profile(g, seed=seed, ramp_up=(30, 80), ramp_down=(220, 270))
        free.append(simulate(specs, units, g, "optimal", 300.0)["mean_response"])
        jam.append(simulate(specs, units, g, "optimal", 300.0, traffic=profile)["mean_response"])
    assert sum(jam) / len(jam) > sum(free) / len(free)


# ---------- API ----------
@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "t.db"))


def congested(client):
    return [e for e in client.get("/city").json()["edges"] if e["multiplier"] > 1.0]


def test_rush_hour_endpoint_is_reproducible_and_clearable(client):
    out = client.post("/traffic/rush-hour?seed=3&fraction=0.4").json()
    first = congested(client)
    assert len(first) == out["congested_roads"] > 0
    client.post("/traffic/rush-hour?seed=3&fraction=0.4")
    assert congested(client) == first                                  # replaces, not stacks
    assert client.delete("/traffic").json()["status"] == "cleared"
    assert congested(client) == []
    assert client.post("/traffic/rush-hour?fraction=5").status_code == 422
