"""Resource Manager: in-memory view of units and their availability."""
from .models import Resource


class ResourceManager:
    def __init__(self, resources=None):
        self._res = {r.id: r for r in (resources or [])}

    def add(self, resource: Resource):
        self._res[resource.id] = resource

    def get(self, rid):
        return self._res[rid]

    def all(self):
        return list(self._res.values())

    def available(self, rtype=None):
        return [r for r in self._res.values()
                if r.available and (rtype is None or r.type == rtype)]

    def dispatch(self, rid):
        r = self._res[rid]
        if not r.available:
            raise ValueError(f"resource {rid} is already busy")
        r.available = False

    def release(self, rid):
        self._res[rid].available = True

    def utilization(self):
        total = len(self._res)
        busy = sum(1 for r in self._res.values() if not r.available)
        return busy / total if total else 0.0
