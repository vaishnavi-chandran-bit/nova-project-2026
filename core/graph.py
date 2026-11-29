"""City road network: Dijkstra (all destinations), A* (one destination), traffic.

Edge weight = free-flow travel time in minutes. Congestion is modelled with a
per-edge multiplier >= 1 applied on top of the base time.
"""
import heapq
import math
from collections import defaultdict
from dataclasses import dataclass, field

INF = float("inf")


@dataclass
class Route:
    minutes: float
    path: list = field(default_factory=list)
    expanded: int = 0            # nodes popped from the frontier (search effort)
    algo: str = "astar"


class CityGraph:
    def __init__(self):
        self._adj = defaultdict(list)     # u -> [(v, base_minutes)]
        self._mult = {}                   # (u, v) -> congestion multiplier
        self._coords = {}                 # node -> (x, y) for the A* heuristic
        self._cache = {}                  # source -> (dist, prev)
        self._hscale = None               # cached heuristic scale

    # ---------- construction ----------
    def add_edge(self, u, v, minutes, bidirectional=True):
        if minutes < 0:
            raise ValueError("travel time cannot be negative")
        self._adj[u].append((v, minutes))
        self._adj[v]                      # make sure v exists as a node
        if bidirectional:
            self._adj[v].append((u, minutes))
        self._invalidate()

    def set_coord(self, node, x, y):
        self._coords[node] = (float(x), float(y))
        self._hscale = None

    @property
    def nodes(self):
        return list(self._adj.keys())

    def has_node(self, n):
        return n in self._adj

    def coord(self, node):
        return self._coords.get(node)

    def edges(self):
        """Unique undirected roads as dicts: a, b, base minutes, current multiplier."""
        out = []
        for u, nbrs in self._adj.items():
            for v, base in nbrs:
                if u < v:
                    out.append({"a": u, "b": v, "minutes": base,
                                "multiplier": self._mult.get((u, v), 1.0)})
        return sorted(out, key=lambda e: (e["a"], e["b"]))

    def has_edge(self, u, v):
        return any(nb == v for nb, _ in self._adj.get(u, []))

    # ---------- traffic ----------
    def set_traffic(self, u, v, multiplier, bidirectional=True):
        """Slow the road u-v by `multiplier` (>= 1; 1 = free flow)."""
        if multiplier < 1.0:
            raise ValueError("traffic multiplier must be >= 1")
        if not self.has_edge(u, v):
            raise ValueError(f"no road between {u} and {v}")
        self._mult[(u, v)] = multiplier
        if bidirectional and self.has_edge(v, u):
            self._mult[(v, u)] = multiplier
        self._invalidate()

    def set_traffic_many(self, items):
        """Apply [(u, v, multiplier), ...] at once (both directions), invalidating caches once."""
        items = list(items)
        for u, v, m in items:
            if m < 1.0:
                raise ValueError("traffic multiplier must be >= 1")
            if not self.has_edge(u, v):
                raise ValueError(f"no road between {u} and {v}")
        for u, v, m in items:
            self._mult[(u, v)] = m
            if self.has_edge(v, u):
                self._mult[(v, u)] = m
        self._invalidate()

    def clear_traffic(self):
        self._mult.clear()
        self._invalidate()

    def _w(self, u, v, base):
        return base * self._mult.get((u, v), 1.0)

    def _invalidate(self):
        self._cache.clear()
        self._hscale = None

    # ---------- Dijkstra from one source to everywhere (used by allocation) ----------
    def dijkstra(self, source):
        """Return (dist, prev) from `source`. Cached until the graph changes."""
        if source not in self._adj:
            raise ValueError(f"unknown node {source}")
        if source in self._cache:
            return self._cache[source]

        dist = {n: INF for n in self._adj}
        prev = {}
        dist[source] = 0.0
        heap = [(0.0, source)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist[u]:
                continue                  # stale entry
            for v, base in self._adj[u]:
                nd = d + self._w(u, v, base)
                if nd < dist[v]:
                    dist[v] = nd
                    prev[v] = u
                    heapq.heappush(heap, (nd, v))
        self._cache[source] = (dist, prev)
        return dist, prev

    def travel_time(self, a, b):
        if b not in self._adj:
            raise ValueError(f"unknown node {b}")
        return self.dijkstra(a)[0][b]

    def shortest_path(self, a, b):
        """Return (minutes, [nodes]) or (INF, []) if unreachable."""
        dist, prev = self.dijkstra(a)
        if b not in dist:
            raise ValueError(f"unknown node {b}")
        if dist[b] == INF:
            return INF, []
        path = [b]
        while path[-1] != a:
            path.append(prev[path[-1]])
        return dist[b], path[::-1]

    # ---------- point-to-point search (A* or early-exit Dijkstra) ----------
    def _heuristic_scale(self):
        """Smallest (current minutes per unit of distance) over all roads.

        h(n) = scale * euclid(n, goal) never overestimates and is consistent,
        so A* returns optimal routes. Recomputed whenever traffic changes.
        """
        if self._hscale is None:
            best = INF
            for u, nbrs in self._adj.items():
                if u not in self._coords:
                    continue
                for v, base in nbrs:
                    if v in self._coords:
                        d = math.dist(self._coords[u], self._coords[v])
                        if d > 0:
                            best = min(best, self._w(u, v, base) / d)
            self._hscale = 0.0 if best == INF else best
        return self._hscale

    def route(self, a, b, algo="astar"):
        """Best route a -> b. algo: 'astar' or 'dijkstra' (same answer, different effort)."""
        if a not in self._adj or b not in self._adj:
            raise ValueError("unknown node")
        if algo not in ("astar", "dijkstra"):
            raise ValueError("algo must be 'astar' or 'dijkstra'")

        use_h = algo == "astar" and b in self._coords
        scale = self._heuristic_scale() if use_h else 0.0
        goal = self._coords.get(b)

        def h(n):
            if not use_h or n not in self._coords:
                return 0.0
            return scale * math.dist(self._coords[n], goal)

        g, prev, closed, expanded = {a: 0.0}, {}, set(), 0
        heap = [(h(a), 0.0, a)]
        while heap:
            _, gc, u = heapq.heappop(heap)
            if u in closed:
                continue
            closed.add(u)
            expanded += 1
            if u == b:
                break
            for v, base in self._adj[u]:
                ng = gc + self._w(u, v, base)
                if ng < g.get(v, INF):
                    g[v], prev[v] = ng, u
                    heapq.heappush(heap, (ng + h(v), ng, v))

        if b not in closed:
            return Route(INF, [], expanded, algo)
        path = [b]
        while path[-1] != a:
            path.append(prev[path[-1]])
        return Route(g[b], path[::-1], expanded, algo)
