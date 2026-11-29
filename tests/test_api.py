import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "test.db"))


def test_full_dispatch_flow(client):
    client.post("/resources", json={"type": "ambulance", "location": 0})
    client.post("/resources", json={"type": "ambulance", "location": 63})
    r = client.post("/emergencies", json={"type": "medical", "location": 1,
                                          "victims": 1, "description": "cardiac arrest"})
    assert r.status_code == 201 and r.json()["severity"] > 5

    out = client.post("/allocate").json()
    assert len(out["assignments"]) == 1 and out["assignments"][0]["resource_id"] == 1
    assert out["unserved"] == []

    assert client.get("/emergencies").json()[0]["status"] == "assigned"
    assert {x["status"] for x in client.get("/resources").json()} == {"dispatched", "available"}

    assert client.post("/emergencies/1/resolve").json()["status"] == "resolved"
    assert all(x["status"] == "available" for x in client.get("/resources").json())


def test_shortage_keeps_emergency_pending(client):
    client.post("/emergencies", json={"type": "fire", "location": 5})
    out = client.post("/allocate").json()
    assert out["unserved"] and any(c["kind"] == "shortage" for c in out["conflicts"])
    assert client.get("/emergencies").json()[0]["status"] == "pending"


def test_validation(client):
    assert client.post("/resources", json={"type": "ambulance", "location": 999}).status_code == 422
    assert client.post("/emergencies", json={"type": "alien", "location": 1}).status_code == 422
    assert client.post("/allocate?strategy=magic").status_code == 422
    assert client.post("/emergencies/42/resolve").status_code == 404


def test_metrics_endpoint(client):
    client.post("/resources", json={"type": "police", "location": 2})
    client.post("/emergencies", json={"type": "crime", "location": 3})
    client.post("/allocate")
    m = client.get("/metrics").json()
    assert m["assignments_made"] == 1 and m["resource_utilization"] == 1.0
