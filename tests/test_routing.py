import random

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core.graph import CityGraph, INF
from simulation.city import apply_rush_hour, build_demo_city


def test_astar_matches_dijkstra_free_flow_and_rush_hour():
    rng = random.Random(11)
    for g in (build_demo_city(15), apply_rush_hour(build_demo_city(15), 15)):
        for _ in range(150):
            a, b = rng.choice(g.nodes), rng.choice(g.nodes)
            d, s = g.route(a, b, "dijkstra"), g.route(a, b, "astar")
            assert s.minutes == pytest.approx(d.minutes)
            assert s.minutes == pytest.approx(g.travel_time(a, b))   # matches the full SSSP too
            assert s.path[0] == a and s.path[-1] == b


def test_astar_expands_no_more_nodes_than_dijkstra_on_average():
    g, rng = build_demo_city(25), random.Random(2)
    pairs = [(rng.choice(g.nodes), rng.choice(g.nodes)) for _ in range(100)]
    d = sum(g.route(a, b, "dijkstra").expanded for a, b in pairs)
    s = sum(g.route(a, b, "astar").expanded for a, b in pairs)
    assert s < d


def test_traffic_slows_route_and_clear_restores_it():
    g = CityGraph()
    for n in range(3):
        g.set_coord(n, n, 0)
    g.add_edge(0, 1, 2)
    g.add_edge(1, 2, 2)
    assert g.route(0, 2).minutes == 4
    g.set_traffic(1, 2, 3)
    assert g.route(0, 2).minutes == 8 and g.travel_time(0, 2) == 8   # SSSP cache refreshed
    g.clear_traffic()
    assert g.route(0, 2).minutes == 4


def test_traffic_can_change_which_road_is_fastest():
    g = CityGraph()
    for n, (x, y) in enumerate([(0, 0), (1, 0), (0, 1), (1, 1)]):
        g.set_coord(n, x, y)
    g.add_edge(0, 1, 1)
    g.add_edge(1, 3, 1)       # top route: 2 min
    g.add_edge(0, 2, 1.5)
    g.add_edge(2, 3, 1.5)     # bottom route: 3 min
    assert g.route(0, 3).path == [0, 1, 3]
    g.set_traffic(0, 1, 4)    # top route now 5 min
    r = g.route(0, 3)
    assert r.path == [0, 2, 3] and r.minutes == 3


def test_invalid_traffic_and_unreachable():
    g = CityGraph()
    g.add_edge(0, 1, 1)
    g.add_edge(5, 6, 1)
    with pytest.raises(ValueError):
        g.set_traffic(0, 1, 0.5)
    with pytest.raises(ValueError):
        g.set_traffic(0, 6, 2)
    assert g.route(0, 5).minutes == INF


def test_nodes_without_coordinates_fall_back_to_dijkstra_behaviour():
    g = CityGraph()
    g.add_edge(0, 1, 1)
    g.add_edge(1, 2, 1)
    assert g.route(0, 2, "astar").minutes == 2


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "t.db"))


def test_route_endpoint_and_traffic_endpoints(client):
    free = client.get("/route", params={"src": 0, "dst": 63}).json()
    assert free["path"][0] == 0 and free["path"][-1] == 63
    assert client.get("/route", params={"src": 0, "dst": 63, "algo": "dijkstra"}).json()["minutes"] \
        == pytest.approx(free["minutes"])

    a, b = free["path"][0], free["path"][1]
    assert client.post("/traffic", json={"node_a": a, "node_b": b, "multiplier": 5}).status_code == 200
    jam = client.get("/route", params={"src": 0, "dst": 63}).json()
    assert jam["minutes"] >= free["minutes"]

    assert client.delete("/traffic").json()["status"] == "cleared"
    assert client.get("/route", params={"src": 0, "dst": 63}).json()["minutes"] == free["minutes"]


def test_route_and_traffic_validation(client):
    assert client.get("/route", params={"src": 0, "dst": 999}).status_code == 422
    assert client.get("/route", params={"src": 0, "dst": 1, "algo": "bfs"}).status_code == 422
    assert client.post("/traffic", json={"node_a": 0, "node_b": 63, "multiplier": 2}).status_code == 422  # no such road
    assert client.post("/traffic", json={"node_a": 0, "node_b": 1, "multiplier": 0.5}).status_code == 422


def test_traffic_changes_dispatch_eta(client):
    client.post("/resources", json={"type": "ambulance", "location": 0})
    client.post("/emergencies", json={"type": "medical", "location": 9})
    eta_free = client.post("/allocate").json()["assignments"][0]["eta_minutes"]
    client.post("/emergencies/1/resolve")

    for a, b in [(0, 1), (0, 8)]:                      # jam both roads out of the station
        client.post("/traffic", json={"node_a": a, "node_b": b, "multiplier": 4})
    client.post("/emergencies", json={"type": "medical", "location": 9})
    eta_jam = client.post("/allocate").json()["assignments"][0]["eta_minutes"]
    assert eta_jam > eta_free
