"""Priority Engine: severity + waiting time (aging) -> priority score."""

AGING_RATE = 0.05   # +5% priority per minute waited, prevents starvation


def priority_score(severity, wait_minutes=0.0, aging_rate=AGING_RATE):
    return severity * (1.0 + aging_rate * max(0.0, wait_minutes))


def emergency_priority(emergency, now=0.0):
    return priority_score(emergency.severity, now - emergency.reported_at)


def rank_emergencies(emergencies, now=0.0):
    """Highest priority first; ties broken by earlier report, then id."""
    return sorted(
        emergencies,
        key=lambda e: (-emergency_priority(e, now), e.reported_at, e.id),
    )
