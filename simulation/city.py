"""Demo city: a grid of intersections with random travel times."""
import random
from core.graph import CityGraph


def build_demo_city(size=8, seed=42):
    """size x size grid; node id = row * size + col; edges 1-4 minutes."""
    rng = random.Random(seed)
    g = CityGraph()
    for r in range(size):
        for c in range(size):
            n = r * size + c
            g.set_coord(n, c, r)
            if c + 1 < size:
                g.add_edge(n, n + 1, round(rng.uniform(1, 4), 1))
            if r + 1 < size:
                g.add_edge(n, n + size, round(rng.uniform(1, 4), 1))
    return g


def apply_rush_hour(graph, size=8, fraction=0.3, low=1.5, high=3.0, seed=7):
    """Congest a random fraction of the grid's roads by a factor in [low, high]."""
    rng = random.Random(seed)
    for r in range(size):
        for c in range(size):
            n = r * size + c
            for m in ((n + 1) if c + 1 < size else None, (n + size) if r + 1 < size else None):
                if m is not None and rng.random() < fraction:
                    graph.set_traffic(n, m, round(rng.uniform(low, high), 2))
    return graph
