import pytest

from src.attestation.measurements import (
    KNOWN_GOOD,
    MeasurementProfile,
    Measurements,
    collect_measurements,
)


@pytest.mark.parametrize("invalid_value", ["", "  ", None, 123])
@pytest.mark.parametrize("field", ["firmware_hash", "software_hash", "config_hash"])
def test_measurements_reject_empty_or_non_string_values(field, invalid_value):
    values = {
        "firmware_hash": KNOWN_GOOD.firmware_hash,
        "software_hash": KNOWN_GOOD.software_hash,
        "config_hash": KNOWN_GOOD.config_hash,
    }
    values[field] = invalid_value

    with pytest.raises(ValueError, match=f"{field} cannot be empty"):
        Measurements(**values)


def test_measurement_profiles_are_explicit_and_repeatable():
    trusted = collect_measurements(MeasurementProfile.TRUSTED)
    degraded = collect_measurements(MeasurementProfile.DEGRADED)
    compromised = collect_measurements(MeasurementProfile.COMPROMISED)

    assert trusted == KNOWN_GOOD
    assert degraded.firmware_hash == KNOWN_GOOD.firmware_hash
    assert degraded.software_hash == KNOWN_GOOD.software_hash
    assert degraded.config_hash != KNOWN_GOOD.config_hash
    assert compromised.firmware_hash == KNOWN_GOOD.firmware_hash
    assert compromised.software_hash != KNOWN_GOOD.software_hash


def test_collect_measurements_rejects_unknown_profile():
    with pytest.raises(ValueError, match="Unknown measurement profile"):
        collect_measurements("compromized")
