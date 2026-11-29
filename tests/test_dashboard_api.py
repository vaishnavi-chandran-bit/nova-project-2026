import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "d.db"))


def test_city_endpoint_describes_the_grid(client):
    city = client.get("/city").json()
    assert city["size"] == 8 and len(city["nodes"]) == 64
    assert len(city["edges"]) == 2 * 8 * 7                  # unique undirected roads
    assert city["nodes"][9] == {"id": 9, "x": 1.0, "y": 1.0}
    client.post("/traffic", json={"node_a": 0, "node_b": 1, "multiplier": 4})
    edge = next(e for e in client.get("/city").json()["edges"] if (e["a"], e["b"]) == (0, 1))
    assert edge["multiplier"] == 4.0


def test_demo_scenario_is_reproducible_and_valid(client):
    assert client.post("/demo/scenario?seed=3&emergencies=6&units=12").status_code == 200
    first = (client.get("/emergencies").json(), client.get("/resources").json())
    assert len(first[0]) == 6 and len(first[1]) == 12
    assert {r["type"] for r in first[1]} == {"ambulance", "fire_truck", "police"}
    assert all(e["age_minutes"] >= 0 for e in first[0])

    client.post("/demo/scenario?seed=3&emergencies=6&units=12")
    again = (client.get("/emergencies").json(), client.get("/resources").json())
    strip = lambda rows: [{k: v for k, v in r.items() if k not in ("reported_at", "age_minutes")} for r in rows]
    assert strip(first[0]) == strip(again[0]) and strip(first[1]) == strip(again[1])
    assert client.post("/demo/scenario?emergencies=99").status_code == 422


def test_compare_is_a_dry_run(client):
    client.post("/demo/scenario?seed=5&emergencies=5&units=8")
    before = (client.get("/emergencies").json(), client.get("/resources").json())
    out = client.post("/compare").json()

    assert set(out["strategies"]) == {"greedy", "optimal"}
    g, o = (out["strategies"][k]["metrics"] for k in ("greedy", "optimal"))
    assert o["objective_cost"] <= g["objective_cost"] + 1e-6
    for plan in out["strategies"].values():
        assert all(len(a["path"]) >= 1 for a in plan["assignments"])
    assert out["pending_emergencies"] == 5

    after = (client.get("/emergencies").json(), client.get("/resources").json())
    strip = lambda rows: [{k: v for k, v in r.items() if k != "age_minutes"} for r in rows]
    assert strip(before[0]) == strip(after[0]) and before[1] == after[1]      # nothing changed
    assert client.get("/assignments").json() == []


def test_compare_with_nothing_pending(client):
    out = client.post("/compare").json()
    assert out["pending_emergencies"] == 0 and out["objective_improvement_pct"] == 0.0


def test_assignments_endpoint_returns_paths_after_dispatch(client):
    client.post("/resources", json={"type": "ambulance", "location": 0})
    client.post("/emergencies", json={"type": "medical", "location": 9})
    client.post("/allocate")
    rows = client.get("/assignments").json()
    assert len(rows) == 1 and rows[0]["path"][0] == 0 and rows[0]["path"][-1] == 9
    client.post("/emergencies/1/resolve")
    assert client.get("/assignments").json() == []


def test_reset_clears_everything_and_restarts_ids(client):
    client.post("/demo/scenario?seed=2")
    client.post("/traffic", json={"node_a": 0, "node_b": 1, "multiplier": 3})
    assert client.post("/reset").json()["status"] == "reset"
    assert client.get("/emergencies").json() == [] and client.get("/resources").json() == []
    assert all(e["multiplier"] == 1.0 for e in client.get("/city").json()["edges"])
    assert client.post("/resources", json={"type": "police", "location": 1}).json()["id"] == 1


def test_dashboard_is_served(client):
    page = client.get("/dashboard/")
    assert page.status_code == 200 and "NOVA Command Center" in page.text
    assert client.get("/dashboard/app.js").status_code == 200
    assert client.get("/dashboard/style.css").status_code == 200
    root = client.get("/", follow_redirects=False)
    assert root.status_code in (302, 307) and root.headers["location"] == "/dashboard/"
