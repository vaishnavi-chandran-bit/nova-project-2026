"""NOVA FastAPI backend.   Run:  uvicorn app.main:app --reload"""
import json
import logging
import os
import random
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core.analyzer import analyze_severity, required_resources
from core.allocator import STRATEGIES
from core.conflicts import detect_conflicts
from core.metrics import compute_metrics
from core.models import Emergency, EmergencyType, Resource, ResourceType
from core.traffic import rush_hour_profile
from db.database import Database
from simulation.city import build_demo_city


class ResourceIn(BaseModel):
    type: ResourceType
    location: int


class EmergencyIn(BaseModel):
    type: EmergencyType
    location: int
    victims: int = Field(0, ge=0)
    description: str = ""


class TrafficIn(BaseModel):
    node_a: int
    node_b: int
    multiplier: float = Field(..., ge=1.0, le=10.0)


DASHBOARD_DIR = Path(__file__).resolve().parent.parent / "dashboard"
DEMO_PHRASES = ["", "", "", "minor", "unconscious", "trapped", "not breathing", "bleeding", "spreading"]


def _now():
    return time.time() / 60.0      # minutes


def _load_model_from_env():
    """Load the optional ML severity model named by NOVA_SEVERITY_MODEL, if any."""
    path = os.environ.get("NOVA_SEVERITY_MODEL")
    if not path:
        return None
    try:
        from core.severity_model import SeverityModel   # needs scikit-learn
        return SeverityModel.load(path)
    except Exception as exc:                            # fall back to rules, keep serving
        logging.getLogger("nova").warning("severity model not loaded (%s); using rules", exc)
        return None


def create_app(db_path="nova.db", graph=None, severity_model=None):
    app = FastAPI(title="NOVA - Emergency Resource Allocation")
    db = Database(db_path)
    city = graph or build_demo_city()
    model = severity_model or _load_model_from_env()

    def score_severity(e):
        """ML severity when a model is loaded and works; rule-based otherwise."""
        if model is not None:
            try:
                value = float(model.predict_one(e.type, e.victims, e.description))
                return round(min(10.0, max(1.0, value)), 2), "ml"
            except Exception:
                logging.getLogger("nova").exception("severity model failed; using rules")
        return analyze_severity(e.type, e.victims, e.description), "rules"

    def check_node(n):
        if not city.has_node(n):
            raise HTTPException(422, f"location {n} is not a node in the city graph")

    def load_state(c):
        """Pending/partial emergencies and all units, as core model objects."""
        e_rows = c.execute(
            "SELECT * FROM emergencies WHERE status IN ('pending','partial') ORDER BY id").fetchall()
        r_rows = c.execute("SELECT * FROM resources ORDER BY id").fetchall()
        emergencies = [
            Emergency(r["id"], EmergencyType(r["type"]), r["location"], r["severity"],
                      {ResourceType(k): v for k, v in json.loads(r["requirements"]).items()},
                      r["reported_at"], r["victims"])
            for r in e_rows]
        resources = [Resource(r["id"], ResourceType(r["type"]), r["location"],
                              r["status"] == "available") for r in r_rows]
        return emergencies, resources

    # ---------- resources ----------
    @app.post("/resources", status_code=201)
    def add_resource(r: ResourceIn):
        check_node(r.location)
        with db.connect() as c:
            cur = c.execute("INSERT INTO resources(type, location) VALUES (?, ?)",
                            (r.type.value, r.location))
            return {"id": cur.lastrowid, **r.model_dump(mode="json"), "status": "available"}

    @app.get("/resources")
    def list_resources():
        with db.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM resources ORDER BY id")]

    # ---------- emergencies ----------
    @app.post("/emergencies", status_code=201)
    def report_emergency(e: EmergencyIn):
        check_node(e.location)
        severity, source = score_severity(e)
        req = {k.value: v for k, v in required_resources(e.type, e.victims).items()}
        with db.connect() as c:
            cur = c.execute(
                "INSERT INTO emergencies(type, location, victims, description, severity,"
                " requirements, reported_at) VALUES (?,?,?,?,?,?,?)",
                (e.type.value, e.location, e.victims, e.description, severity,
                 json.dumps(req), _now()))
            return {"id": cur.lastrowid, "severity": severity, "severity_source": source,
                    "requirements": req, "status": "pending"}

    @app.get("/emergencies")
    def list_emergencies(status: Optional[str] = None):
        q, args = "SELECT * FROM emergencies", ()
        if status:
            q, args = q + " WHERE status = ?", (status,)
        with db.connect() as c:
            rows = [dict(r) for r in c.execute(q + " ORDER BY id", args)]
        now = _now()
        for r in rows:
            r["requirements"] = json.loads(r["requirements"])
            r["age_minutes"] = round(max(0.0, now - r["reported_at"]), 1)
        return rows

    @app.post("/emergencies/{eid}/resolve")
    def resolve(eid: int):
        """Mark resolved and free the units assigned to it."""
        with db.connect() as c:
            if not c.execute("SELECT 1 FROM emergencies WHERE id = ?", (eid,)).fetchone():
                raise HTTPException(404, "emergency not found")
            c.execute("UPDATE resources SET status='available' WHERE id IN "
                      "(SELECT resource_id FROM assignments WHERE emergency_id=? AND active=1)", (eid,))
            c.execute("UPDATE assignments SET active=0 WHERE emergency_id=?", (eid,))
            c.execute("UPDATE emergencies SET status='resolved' WHERE id=?", (eid,))
        return {"id": eid, "status": "resolved"}

    # ---------- allocation ----------
    @app.post("/allocate")
    def allocate(strategy: str = Query("optimal", pattern="^(optimal|greedy)$")):
        now = _now()
        with db.connect() as c:
            emergencies, resources = load_state(c)

            result = STRATEGIES[strategy](emergencies, resources, city, now)
            conflicts = detect_conflicts(emergencies, resources, result, city)
            metrics = compute_metrics(result, emergencies, len(resources), now)

            # persist: assignments, unit status, remaining requirements
            remaining = {e.id: {k.value: v for k, v in e.requirements.items()} for e in emergencies}
            for a in result.assignments:
                c.execute("INSERT INTO assignments(emergency_id, resource_id, eta, strategy)"
                          " VALUES (?,?,?,?)", (a.emergency_id, a.resource_id, a.eta, strategy))
                c.execute("UPDATE resources SET status='dispatched' WHERE id=?", (a.resource_id,))
                remaining[a.emergency_id][a.resource_type.value] -= 1
            for eid, req in remaining.items():
                req = {k: v for k, v in req.items() if v > 0}
                if not req:
                    status = "assigned"
                elif any(a.emergency_id == eid for a in result.assignments):
                    status = "partial"
                else:
                    status = "pending"
                c.execute("UPDATE emergencies SET status=?, requirements=? WHERE id=?",
                          (status, json.dumps(req), eid))

        return {
            "strategy": strategy,
            "assignments": [{"emergency_id": a.emergency_id, "resource_id": a.resource_id,
                             "resource_type": a.resource_type.value, "eta_minutes": round(a.eta, 2)}
                            for a in result.assignments],
            "unserved": [{"emergency_id": eid, "resource_type": t.value}
                         for eid, t in result.unserved],
            "conflicts": [c.__dict__ for c in conflicts],
            "metrics": metrics,
        }

    # ---------- dashboard support ----------
    @app.get("/city")
    def get_city():
        """Road network for drawing the map: node coordinates and edges with congestion."""
        nodes = []
        for n in sorted(city.nodes):
            x, y = city.coord(n) or (0.0, 0.0)
            nodes.append({"id": n, "x": x, "y": y})
        size = int(max((n["x"] for n in nodes), default=0)) + 1
        return {"size": size, "nodes": nodes, "edges": city.edges()}

    @app.post("/compare")
    def compare():
        """Dry run: greedy vs optimal on the current pending calls. Changes nothing."""
        now = _now()
        with db.connect() as c:
            emergencies, resources = load_state(c)
        res_by_id = {r.id: r for r in resources}
        em_by_id = {e.id: e for e in emergencies}
        out = {"pending_emergencies": len(emergencies),
               "available_units": sum(r.available for r in resources), "strategies": {}}
        for name in ("greedy", "optimal"):
            result = STRATEGIES[name](emergencies, resources, city, now)
            assignments = []
            for a in result.assignments:
                _, path = city.shortest_path(res_by_id[a.resource_id].location,
                                             em_by_id[a.emergency_id].location)
                assignments.append({"emergency_id": a.emergency_id, "resource_id": a.resource_id,
                                    "resource_type": a.resource_type.value,
                                    "eta_minutes": round(a.eta, 2), "path": path})
            out["strategies"][name] = {
                "assignments": assignments,
                "unserved": [{"emergency_id": eid, "resource_type": t.value}
                             for eid, t in result.unserved],
                "conflicts": [x.__dict__ for x in
                              detect_conflicts(emergencies, resources, result, city)],
                "metrics": compute_metrics(result, emergencies, len(resources), now),
            }
        g = out["strategies"]["greedy"]["metrics"]["objective_cost"]
        o = out["strategies"]["optimal"]["metrics"]["objective_cost"]
        out["objective_improvement_pct"] = round(100 * (g - o) / g, 1) if g > 0 else 0.0
        return out

    @app.get("/assignments")
    def list_assignments():
        """Active assignments with the current best path from unit to emergency."""
        with db.connect() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT a.id, a.emergency_id, a.resource_id, a.eta, a.strategy, "
                "r.type AS resource_type, r.location AS from_node, e.location AS to_node "
                "FROM assignments a JOIN resources r ON r.id = a.resource_id "
                "JOIN emergencies e ON e.id = a.emergency_id WHERE a.active = 1 ORDER BY a.id")]
        for r in rows:
            r["eta"] = round(r["eta"], 2)
            r["path"] = city.shortest_path(r["from_node"], r["to_node"])[1]
        return rows

    @app.post("/demo/scenario")
    def demo_scenario(seed: int = 1, emergencies: int = Query(5, ge=1, le=15),
                      units: int = Query(10, ge=1, le=40)):
        """Wipe all data and load a reproducible random scenario (for demos)."""
        rng = random.Random(seed)
        db.clear()
        city.clear_traffic()
        nodes = sorted(city.nodes)
        types = rng.choices(list(ResourceType), [0.45, 0.30, 0.25], k=units)
        for i in range(min(3, units)):                  # make sure every unit type exists
            types[i] = list(ResourceType)[i]
        now = _now()
        with db.connect() as c:
            for t in types:
                c.execute("INSERT INTO resources(type, location) VALUES (?, ?)",
                          (t.value, rng.choice(nodes)))
            for _ in range(emergencies):
                etype = rng.choices(list(EmergencyType), [0.40, 0.25, 0.15, 0.20])[0]
                victims = rng.choices(range(6), [3, 3, 2, 1, 1, 1])[0]
                payload = EmergencyIn(type=etype, location=rng.choice(nodes), victims=victims,
                                      description=rng.choice(DEMO_PHRASES))
                severity, _ = score_severity(payload)
                req = {k.value: v for k, v in required_resources(etype, victims).items()}
                c.execute("INSERT INTO emergencies(type, location, victims, description, severity,"
                          " requirements, reported_at) VALUES (?,?,?,?,?,?,?)",
                          (etype.value, payload.location, victims, payload.description, severity,
                           json.dumps(req), now - rng.uniform(0, 12)))
        return {"seed": seed, "emergencies": emergencies, "units": units}

    @app.post("/reset")
    def reset():
        """Delete all emergencies, units and assignments, and clear traffic."""
        db.clear()
        city.clear_traffic()
        return {"status": "reset"}

    # ---------- routing & traffic ----------
    @app.get("/route")
    def get_route(src: int, dst: int,
                  algo: str = Query("astar", pattern="^(astar|dijkstra)$")):
        check_node(src)
        check_node(dst)
        r = city.route(src, dst, algo)
        if r.minutes == float("inf"):
            raise HTTPException(404, "no route between these locations")
        return {"algo": r.algo, "minutes": round(r.minutes, 2), "path": r.path,
                "nodes_expanded": r.expanded}

    @app.post("/traffic")
    def set_traffic(t: TrafficIn):
        """Congest one road (both directions). Affects /route and /allocate ETAs."""
        try:
            city.set_traffic(t.node_a, t.node_b, t.multiplier)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return {"node_a": t.node_a, "node_b": t.node_b, "multiplier": t.multiplier}

    @app.post("/traffic/rush-hour")
    def rush_hour(fraction: float = Query(0.3, ge=0.05, le=1.0), seed: int = 7):
        """Replace current traffic with a reproducible peak rush hour (2-4x on a random subset of roads)."""
        city.clear_traffic()
        profile = rush_hour_profile(city, seed=seed, fraction=fraction)
        profile.apply_peak(city)
        return {"seed": seed, "fraction": fraction, "congested_roads": len(profile.peaks)}

    @app.delete("/traffic")
    def clear_traffic():
        city.clear_traffic()
        return {"status": "cleared"}

    # ---------- metrics ----------
    @app.get("/metrics")
    def overall_metrics():
        with db.connect() as c:
            row = c.execute("SELECT COUNT(*) n, AVG(eta) avg_eta, MAX(eta) max_eta "
                            "FROM assignments").fetchone()
            res = c.execute("SELECT COUNT(*) total, "
                            "SUM(status='dispatched') busy FROM resources").fetchone()
            by_status = {r["status"]: r["n"] for r in c.execute(
                "SELECT status, COUNT(*) n FROM emergencies GROUP BY status")}
        total = res["total"] or 0
        return {
            "assignments_made": row["n"],
            "avg_eta_minutes": round(row["avg_eta"], 2) if row["avg_eta"] is not None else None,
            "max_eta_minutes": round(row["max_eta"], 2) if row["max_eta"] is not None else None,
            "resource_utilization": round((res["busy"] or 0) / total, 3) if total else 0.0,
            "emergencies_by_status": by_status,
        }

    # ---------- dashboard (static files) ----------
    if DASHBOARD_DIR.is_dir():
        app.mount("/dashboard", StaticFiles(directory=DASHBOARD_DIR, html=True), name="dashboard")

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/dashboard/")

    return app


app = create_app()
