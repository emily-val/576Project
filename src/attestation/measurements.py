
from dataclasses import asdict, dataclass
from enum import Enum


@dataclass(frozen=True)
class Measurements:
    firmware_hash: str
    software_hash: str
    config_hash: str

    def __post_init__(self) -> None:
        for name, value in (
            ("firmware_hash", self.firmware_hash),
            ("software_hash", self.software_hash),
            ("config_hash", self.config_hash),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} cannot be empty")


class MeasurementProfile(Enum):
    TRUSTED = "trusted"
    DEGRADED = "degraded"
    COMPROMISED = "compromised"


# Example known-good measurements approved by the ground station.
# Replace these placeholders with real measurements later.
KNOWN_GOOD = Measurements(
    firmware_hash="firmware_hash_abc123",
    software_hash="software_hash_def456",
    config_hash="config_hash_ghi789",
)


def collect_measurements(
    profile: MeasurementProfile = MeasurementProfile.TRUSTED,
) -> Measurements:
    """
    Simulate collecting measurements from a drone.

    Profiles let us test how the verifier responds to different
    drone states. They do NOT inspect the actual running system.
    """
    if profile == MeasurementProfile.TRUSTED:
        return KNOWN_GOOD

    if profile == MeasurementProfile.DEGRADED:
        # Software is unchanged, but the configuration differs.
        return Measurements(
            firmware_hash=KNOWN_GOOD.firmware_hash,
            software_hash=KNOWN_GOOD.software_hash,
            config_hash="modified_config_hash",
        )

    if profile == MeasurementProfile.COMPROMISED:
        # Simulate modified drone software.
        return Measurements(
            firmware_hash=KNOWN_GOOD.firmware_hash,
            software_hash="modified_software_hash",
            config_hash=KNOWN_GOOD.config_hash,
        )

    raise ValueError(f"Unknown measurement profile: {profile!r}")


def measurements_to_dict(measurements: Measurements) -> dict:
    return asdict(measurements)
