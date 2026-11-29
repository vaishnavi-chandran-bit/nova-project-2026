from core.graph import CityGraph, INF
import pytest


def make():
    g = CityGraph()
    g.add_edge(0, 1, 2)
    g.add_edge(1, 2, 2)
    g.add_edge(0, 2, 10)        # slower direct road
    g.add_edge(5, 6, 1)         # disconnected island
    return g


def test_shortest_path_prefers_faster_route():
    t, path = make().shortest_path(0, 2)
    assert t == 4 and path == [0, 1, 2]


def test_unreachable_is_infinite():
    g = make()
    assert g.travel_time(0, 5) == INF
    assert g.shortest_path(0, 5) == (INF, [])


def test_unknown_node_raises():
    with pytest.raises(ValueError):
        make().travel_time(0, 99)


def test_cache_invalidated_on_new_edge():
    g = make()
    assert g.travel_time(0, 2) == 4
    g.add_edge(0, 2, 1)
    assert g.travel_time(0, 2) == 1
