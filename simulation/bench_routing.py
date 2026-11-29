"""Benchmark A* vs Dijkstra on random origin/destination pairs.

Usage:  python -m simulation.bench_routing [--size 40] [--pairs 300]
"""
import argparse
import random
import time

from simulation.city import apply_rush_hour, build_demo_city


def bench(graph, pairs, label):
    stats = {}
    for algo in ("dijkstra", "astar"):
        t0, expanded, costs = time.perf_counter(), 0, []
        for a, b in pairs:
            r = graph.route(a, b, algo)
            expanded += r.expanded
            costs.append(r.minutes)
        stats[algo] = (expanded / len(pairs), 1000 * (time.perf_counter() - t0) / len(pairs), costs)
    assert all(abs(x - y) < 1e-6 for x, y in zip(stats["dijkstra"][2], stats["astar"][2])), \
        "A* and Dijkstra disagree"
    (de, dt, _), (ae, at, _) = stats["dijkstra"], stats["astar"]
    print(f"{label:<12}{de:>14.0f}{ae:>12.0f}{100 * (1 - ae / de):>10.1f}%{dt:>12.3f}{at:>10.3f}{dt / at:>8.2f}x")


def main(size=40, n_pairs=300, seed=5):
    rng = random.Random(seed)
    free = build_demo_city(size)
    rush = apply_rush_hour(build_demo_city(size), size)
    nodes = free.nodes
    pairs = [(rng.choice(nodes), rng.choice(nodes)) for _ in range(n_pairs)]
    print(f"{size}x{size} grid ({len(nodes)} nodes), {n_pairs} random pairs; both algorithms return identical costs\n")
    print(f"{'condition':<12}{'Dijkstra exp.':>14}{'A* exp.':>12}{'fewer':>11}{'Dijk ms':>12}{'A* ms':>10}{'speedup':>8}")
    bench(free, pairs, "free flow")
    bench(rush, pairs, "rush hour")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=40)
    ap.add_argument("--pairs", type=int, default=300)
    a = ap.parse_args()
    main(a.size, a.pairs)
