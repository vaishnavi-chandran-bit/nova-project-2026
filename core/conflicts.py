"""Conflict Detector: finds problems in an allocation."""
from collections import defaultdict
from dataclasses import dataclass

INF = float("inf")


@dataclass
class Conflict:
    kind: str            # shortage | partial_fulfilment | contested_unit | late_response
    detail: str
    emergency_ids: list


def detect_conflicts(emergencies, resources, result, graph, late_threshold=15.0):
    by_id = {e.id: e for e in emergencies}
    conflicts = []

    # 1. shortage: slots that could not be served at all
    short = defaultdict(list)
    for eid, rtype in result.unserved:
        short[rtype].append(eid)
    for rtype, eids in short.items():
        conflicts.append(Conflict(
            "shortage",
            f"{len(eids)} {rtype.value} request(s) unserved: no free unit",
            sorted(set(eids))))

    # 2. partial fulfilment: some requirements met, others not
    served = defaultdict(int)
    for a in result.assignments:
        served[a.emergency_id] += 1
    for eid in {eid for eid, _ in result.unserved}:
        if served[eid] > 0:
            conflicts.append(Conflict(
                "partial_fulfilment",
                f"emergency {eid} received only part of its required units",
                [eid]))

    # 3. contested unit: one unit is the nearest choice for several emergencies
    free = [r for r in resources if r.available]
    claims = defaultdict(set)
    for e in emergencies:
        for rtype in e.requirements:
            cands = [(graph.travel_time(r.location, e.location), r.id)
                     for r in free if r.type == rtype]
            cands = [c for c in cands if c[0] < INF]
            if cands:
                claims[min(cands)[1]].add(e.id)
    for rid, eids in claims.items():
        if len(eids) > 1:
            conflicts.append(Conflict(
                "contested_unit",
                f"unit {rid} is the nearest choice for emergencies {sorted(eids)}",
                sorted(eids)))

    # 4. late response for severe emergencies
    for a in result.assignments:
        if a.eta > late_threshold and by_id[a.emergency_id].severity >= 7:
            conflicts.append(Conflict(
                "late_response",
                f"severe emergency {a.emergency_id}: ETA {a.eta:.1f} min exceeds {late_threshold:.0f}",
                [a.emergency_id]))
    return conflicts
