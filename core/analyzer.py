"""Emergency Analyzer: severity scoring and resource requirements."""
import math
from .models import EmergencyType, ResourceType

BASE_SEVERITY = {
    EmergencyType.MEDICAL: 5.0,
    EmergencyType.ACCIDENT: 6.0,
    EmergencyType.FIRE: 7.0,
    EmergencyType.CRIME: 5.5,
}

# keyword -> severity adjustment (matched against the free-text description)
KEYWORDS = {
    "not breathing": 3.0, "cardiac": 3.0, "unconscious": 2.0, "trapped": 2.0,
    "explosion": 2.0, "gas leak": 2.0, "bleeding": 1.5, "spreading": 1.0,
    "minor": -2.0, "no injuries": -2.0, "small": -1.0,
}


def analyze_severity(etype, victims=0, description=""):
    """Rule-based severity in [1, 10]. An ML model can replace this later."""
    text = description.lower()
    score = BASE_SEVERITY[EmergencyType(etype)] + 0.4 * min(victims, 5)
    for word, adj in KEYWORDS.items():
        if word in text:
            score += adj
    return round(min(10.0, max(1.0, score)), 2)


def required_resources(etype, victims=0):
    """How many units of each type the emergency needs."""
    etype = EmergencyType(etype)
    A, F, P = ResourceType.AMBULANCE, ResourceType.FIRE_TRUCK, ResourceType.POLICE
    if etype == EmergencyType.MEDICAL:
        req = {A: 2 if victims >= 4 else 1}
    elif etype == EmergencyType.ACCIDENT:
        req = {A: min(3, max(1, math.ceil(victims / 2))), P: 1}
        if victims >= 3:
            req[F] = 1
    elif etype == EmergencyType.FIRE:
        req = {F: 2 if victims >= 4 else 1}
        if victims > 0:
            req[A] = 1
    else:  # CRIME
        req = {P: 1}
        if victims > 0:
            req[A] = 1
    return req
