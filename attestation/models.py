
from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class DroneIdentity:
    """Identifies a drone and its registered verification key."""
    drone_id: int
    public_key_id: str


@dataclass(frozen=True)
class AttestationChallenge:
    """A verifier's fresh challenge to a specific drone."""
    challenge_id: str
    drone_id: int
    nonce: bytes
    issued_at: float
    expires_at: float


@dataclass(frozen=True)
class SoftwareMeasurement:
    """A cryptographic digest of a measured software component."""
    component: str
    digest_algorithm: str
    digest: str


@dataclass(frozen=True)
class AttestationReport:
    """A drone's measurements bound to an attestation challenge."""
    drone_id: int
    challenge_id: str
    nonce: bytes
    measurements: tuple[SoftwareMeasurement, ...]
    signature: bytes
    public_key_id: str


class VerificationStatus(Enum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


@dataclass(frozen=True)
class VerificationResult:
    """The verifier's decision and an explanation."""
    drone_id: int
    status: VerificationStatus
    reason: str

    @property
    def accepted(self) -> bool:
        return self.status == VerificationStatus.ACCEPTED
