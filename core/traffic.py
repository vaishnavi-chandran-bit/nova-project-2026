"""Time-varying traffic: a rush-hour profile that ramps up, peaks, then fades.

Each congested road has a *peak* multiplier (>= 1). A timeline of (minute, intensity)
points, with intensity in [0, 1], is interpolated linearly; the multiplier applied to
a road at time t is  1 + intensity(t) * (peak - 1).
"""
import random
from dataclasses import dataclass, field


@dataclass
class TrafficProfile:
    peaks: dict                                   # (a, b) -> peak multiplier
    timeline: list = field(default_factory=list)  # [(minute, intensity)], sorted by minute

    def intensity(self, t):
        pts = self.timeline
        if not pts:
            return 0.0
        if t <= pts[0][0]:
            return pts[0][1]
        for (t0, i0), (t1, i1) in zip(pts, pts[1:]):
            if t <= t1:
                return i0 + (i1 - i0) * (t - t0) / (t1 - t0) if t1 > t0 else i1
        return pts[-1][1]

    def phase(self, t):
        """'pre' (before the rush), 'ramp', 'peak' (full intensity), or 'post' (after it)."""
        i = self.intensity(t)
        if i >= 0.99:
            return "peak"
        if i > 0.01:
            return "ramp"
        peak_start = next((m for m, v in self.timeline if v >= 0.99), 0.0)
        return "pre" if t < peak_start else "post"

    def multipliers_at(self, t):
        i = self.intensity(t)
        return [(a, b, round(1.0 + i * (peak - 1.0), 3)) for (a, b), peak in self.peaks.items()]

    def apply(self, graph, t):
        graph.set_traffic_many(self.multipliers_at(t))

    def apply_peak(self, graph):
        """Apply full congestion (every road at its peak multiplier)."""
        graph.set_traffic_many((a, b, peak) for (a, b), peak in self.peaks.items())


def rush_hour_profile(graph, seed=7, fraction=0.3, peak_low=2.0, peak_high=4.0,
                      ramp_up=(60, 150), ramp_down=(300, 390)):
    """Congest a random fraction of roads; congestion ramps up, holds, then eases off."""
    rng = random.Random(seed)
    peaks = {}
    for e in graph.edges():
        if rng.random() < fraction:
            peaks[(e["a"], e["b"])] = round(rng.uniform(peak_low, peak_high), 2)
    timeline = [(0, 0.0), (ramp_up[0], 0.0), (ramp_up[1], 1.0), (ramp_down[0], 1.0), (ramp_down[1], 0.0)]
    return TrafficProfile(peaks, timeline)
