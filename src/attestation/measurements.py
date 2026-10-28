
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Measurements:
    firmware_hash: str
    software_hash: str
    config_hash: str


# Example known-good measurements approved by the ground station.
# Replace these placeholders with real measurements later.
KNOWN_GOOD = Measurements(
    firmware_hash="firmware_hash_abc123",
    software_hash="software_hash_def456",
    config_hash="config_hash_ghi789",
)


def collect_measurements(profile: str = "trusted") -> Measurements:
    """
    Simulate collecting measurements from a drone.

    Profiles let us test how the verifier responds to different
    drone states. They do NOT inspect the actual running system.
    """
    if profile == "trusted":
        return KNOWN_GOOD

    if profile == "degraded":
        # Software is unchanged, but the configuration differs.
        return Measurements(
            firmware_hash=KNOWN_GOOD.firmware_hash,
            software_hash=KNOWN_GOOD.software_hash,
            config_hash="modified_config_hash",
        )

    if profile == "compromised":
        # Simulate modified drone software.
        return Measurements(
            firmware_hash=KNOWN_GOOD.firmware_hash,
            software_hash="modified_software_hash",
            config_hash=KNOWN_GOOD.config_hash,
        )

    raise ValueError(f"Unknown measurement profile: {profile}")


def measurements_to_dict(measurements: Measurements) -> dict:
    return asdict(measurements)
