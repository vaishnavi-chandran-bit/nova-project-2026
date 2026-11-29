import pytest

from core.models import Resource, ResourceType
from core.resources import ResourceManager

A, F = ResourceType.AMBULANCE, ResourceType.FIRE_TRUCK


def make():
    return ResourceManager([Resource(1, A, 0), Resource(2, A, 5), Resource(3, F, 9)])


def test_availability_filtering_and_dispatch_release():
    m = make()
    assert {r.id for r in m.available(A)} == {1, 2}
    m.dispatch(1)
    assert {r.id for r in m.available(A)} == {2} and {r.id for r in m.available()} == {2, 3}
    m.release(1)
    assert {r.id for r in m.available(A)} == {1, 2}


def test_cannot_dispatch_a_busy_unit():
    m = make()
    m.dispatch(2)
    with pytest.raises(ValueError):
        m.dispatch(2)


def test_utilization():
    m = make()
    assert m.utilization() == 0.0
    m.dispatch(1)
    assert m.utilization() == pytest.approx(1 / 3)
    assert ResourceManager().utilization() == 0.0
