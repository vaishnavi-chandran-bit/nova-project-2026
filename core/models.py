"""Plain data models shared by all NOVA modules."""
from dataclasses import dataclass, field
from enum import Enum


class ResourceType(str, Enum):
    AMBULANCE = "ambulance"
    FIRE_TRUCK = "fire_truck"
    POLICE = "police"


class EmergencyType(str, Enum):
    MEDICAL = "medical"
    ACCIDENT = "accident"
    FIRE = "fire"
    CRIME = "crime"


@dataclass
class Emergency:
    id: int
    type: EmergencyType
    location: int                      # node id in the city graph
    severity: float                    # 1 (low) .. 10 (critical)
    requirements: dict                 # {ResourceType: units still needed}
    reported_at: float = 0.0           # minutes (any consistent clock)
    victims: int = 0


@dataclass
class Resource:
    id: int
    type: ResourceType
    location: int                      # node id in the city graph
    available: bool = True
