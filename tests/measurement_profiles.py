# Simulated measurement profiles for the HMAC report tests.
from enum import Enum

from src.attestation.measurements import Measurements
from src.attestation.verifier import KNOWN_GOOD


class MeasurementProfile(Enum):
    TRUSTED = "trusted"
    DEGRADED = "degraded"
    COMPROMISED = "compromised"


def collect_measurements(
    profile: MeasurementProfile = MeasurementProfile.TRUSTED,
) -> Measurements:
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
