"""Allocation Engine: greedy baseline and optimal (Hungarian) assignment.

Every emergency needs N units of some types. We expand each requirement into
one "slot" (emergency, resource_type) per unit, then match units to slots.

Objective (minimised): sum( priority * ETA ) over served slots, plus
UNSERVED_ETA * priority for every slot left unserved. This makes the optimal
solver sacrifice low-priority calls first when resources run out.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment

from .priority import emergency_priority, rank_emergencies

INF = float("inf")
UNSERVED_ETA = 120.0     # minutes; cost of leaving a slot unserved
_BIG = 1e9               # forbids impossible pairs (wrong type / unreachable)


@dataclass
class Assignment:
    emergency_id: int
    resource_id: int
    resource_type: object
    eta: float


@dataclass
class AllocationResult:
    strategy: str
    assignments: list = field(default_factory=list)
    unserved: list = field(default_factory=list)   # [(emergency_id, resource_type)]


def fcfs_rank(emergencies, now=0.0):
    """First-come-first-served order (ignores severity)."""
    return sorted(emergencies, key=lambda e: (e.reported_at, e.id))


def build_slots(emergencies, now=0.0, rank=rank_emergencies):
    """Expand requirements into slots, in the order given by `rank`."""
    slots = []
    for e in rank(emergencies, now):
        for rtype, count in e.requirements.items():
            slots.extend([(e, rtype)] * count)
    return slots


def greedy_allocate(emergencies, resources, graph, now=0.0, rank=rank_emergencies):
    """Baseline: serve emergencies in `rank` order, nearest free unit each."""
    free = {r.id: r for r in resources if r.available}
    result = AllocationResult("greedy")
    for e, rtype in build_slots(emergencies, now, rank):
        best, best_eta = None, INF
        for r in free.values():
            if r.type != rtype:
                continue
            eta = graph.travel_time(r.location, e.location)
            if eta < best_eta:
                best, best_eta = r, eta
        if best is None:
            result.unserved.append((e.id, rtype))
        else:
            del free[best.id]
            result.assignments.append(Assignment(e.id, best.id, rtype, best_eta))
    return result


def fcfs_allocate(emergencies, resources, graph, now=0.0):
    """Weakest baseline: oldest call first, nearest free unit, no priorities."""
    result = greedy_allocate(emergencies, resources, graph, now, rank=fcfs_rank)
    result.strategy = "fcfs"
    return result


def optimal_allocate(emergencies, resources, graph, now=0.0):
    """Hungarian algorithm over the unit x slot cost matrix, O(n^3)."""
    units = [r for r in resources if r.available]
    slots = build_slots(emergencies, now)
    result = AllocationResult("optimal")
    m, n = len(slots), len(units)
    if m == 0:
        return result

    prio = [emergency_priority(e, now) for e, _ in slots]
    etas = np.full((n, m), INF)
    cost = np.full((n + m, m), _BIG)
    for j, (e, rtype) in enumerate(slots):
        for i, r in enumerate(units):
            if r.type == rtype:
                eta = graph.travel_time(r.location, e.location)
                etas[i, j] = eta
                if eta < INF:
                    cost[i, j] = eta * prio[j]
        cost[n:, j] = UNSERVED_ETA * prio[j]       # dummy "unserved" rows

    rows, cols = linear_sum_assignment(cost)
    for i, j in zip(rows, cols):
        e, rtype = slots[j]
        if i < n and etas[i, j] < INF and cost[i, j] < _BIG:
            result.assignments.append(Assignment(e.id, units[i].id, rtype, float(etas[i, j])))
        else:
            result.unserved.append((e.id, rtype))
    return result


STRATEGIES = {"greedy": greedy_allocate, "optimal": optimal_allocate}
