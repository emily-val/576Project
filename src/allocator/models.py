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
    trust: TrustTier = TrustTier.TRUSTED


@dataclass
class Task:
    task_id: int
    x: float
    y: float
    sensitive: bool = False