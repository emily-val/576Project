from dataclasses import dataclass
from enum import Enum


class TrustTier(Enum):
    TRUSTED = "trusted"
    DEGRADED = "degraded"
    UNTRUSTED = "untrusted"


@dataclass
class Drone:
    drone_id: int
    x: float
    y: float
    trust: TrustTier = TrustTier.UNTRUSTED # want to be untrusted by default, untrusted til proven otherwise
    bid_scale: float = 1.0 # this is what gives the drones a way to lie (each individual drones bid = real cost * bid scale)


@dataclass
class Task:
    task_id: int
    x: float
    y: float
    sensitive: bool = False