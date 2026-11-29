"""Monte-Carlo comparison: greedy vs optimal allocation.

Usage:  python -m simulation.run [--scenarios 500] [--seed 1]
"""
import argparse
import random
import statistics

from core.allocator import STRATEGIES
from core.analyzer import analyze_severity, required_resources
from core.metrics import compute_metrics
from core.models import Emergency, EmergencyType, Resource, ResourceType
from simulation.city import build_demo_city


def make_scenario(rng, n_nodes, n_emergencies=6, n_units=12):
    types = list(ResourceType)
    resources = [Resource(i + 1, rng.choice(types), rng.randrange(n_nodes))
                 for i in range(n_units)]
    emergencies = []
    for i in range(n_emergencies):
        etype = rng.choice(list(EmergencyType))
        victims = rng.randint(0, 5)
        emergencies.append(Emergency(
            i + 1, etype, rng.randrange(n_nodes),
            analyze_severity(etype, victims), required_resources(etype, victims),
            reported_at=0.0, victims=victims))
    return emergencies, resources


def run(n_scenarios=500, seed=1, n_units=12):
    rng = random.Random(seed)
    city = build_demo_city()
    nodes = len(city.nodes)
    stats = {name: {"cost": [], "avg_eta": [], "unserved": []} for name in STRATEGIES}

    for _ in range(n_scenarios):
        emergencies, resources = make_scenario(rng, nodes, n_units=n_units)
        for name, fn in STRATEGIES.items():
            res = fn(emergencies, resources, city)
            m = compute_metrics(res, emergencies, len(resources))
            stats[name]["cost"].append(m["objective_cost"])
            stats[name]["avg_eta"].append(m["avg_eta"])
            stats[name]["unserved"].append(m["unserved_slots"])

    print(f"\n{n_scenarios} random scenarios (6 emergencies, {n_units} units, 8x8 city)\n")
    print(f"{'strategy':<10}{'objective cost':>16}{'avg ETA (min)':>16}{'unserved/scn':>14}")
    for name, s in stats.items():
        print(f"{name:<10}{statistics.mean(s['cost']):>16.1f}"
              f"{statistics.mean(s['avg_eta']):>16.2f}{statistics.mean(s['unserved']):>14.2f}")
    g, o = statistics.mean(stats["greedy"]["cost"]), statistics.mean(stats["optimal"]["cost"])
    ge, oe = statistics.mean(stats["greedy"]["avg_eta"]), statistics.mean(stats["optimal"]["avg_eta"])
    print(f"\nOptimal vs greedy: weighted objective -{100 * (g - o) / g:.1f}%, "
          f"average ETA -{100 * (ge - oe) / ge:.1f}%.")
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", type=int, default=500)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    for units in (12, 24):          # scarce vs well-stocked fleet
        run(a.scenarios, a.seed, units)
