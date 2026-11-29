"""Performance Analyzer: response time, utilization, objective cost."""
from .allocator import UNSERVED_ETA
from .priority import emergency_priority


def compute_metrics(result, emergencies, total_resources, now=0.0):
    prio = {e.id: emergency_priority(e, now) for e in emergencies}
    etas = [a.eta for a in result.assignments]
    cost = sum(prio[a.emergency_id] * a.eta for a in result.assignments)
    cost += sum(prio[eid] * UNSERVED_ETA for eid, _ in result.unserved)
    served, unserved = len(result.assignments), len(result.unserved)
    return {
        "strategy": result.strategy,
        "avg_eta": round(sum(etas) / len(etas), 2) if etas else 0.0,
        "max_eta": round(max(etas), 2) if etas else 0.0,
        "served_slots": served,
        "unserved_slots": unserved,
        "service_rate": round(served / (served + unserved), 3) if served + unserved else 1.0,
        "utilization": round(len({a.resource_id for a in result.assignments}) / total_resources, 3)
        if total_resources else 0.0,
        "objective_cost": round(cost, 2),
    }
