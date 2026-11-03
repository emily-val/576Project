from copy import deepcopy

import pytest

from src.attestation.measurements import MeasurementProfile, collect_measurements
from src.attestation.tpm import create_attestation_report, verify_report_signature


SIGNING_KEY = b"demo-key"


def valid_report():
    return create_attestation_report(
        drone_id=0,
        nonce="challenge",
        measurements=collect_measurements(MeasurementProfile.TRUSTED),
        signing_key=SIGNING_KEY,
    )


@pytest.mark.parametrize(
    "report",
    [
        None,
        [],
        {},
        {"payload": {}, "signature": "0" * 64},
        {"payload": {"drone_id": 0}, "signature": "0" * 64},
        {"payload": {"drone_id": 0, "nonce": "challenge", "measurements": []},
         "signature": "0" * 64},
        {"payload": {"drone_id": True, "nonce": "challenge", "measurements": {
            "firmware_hash": "fw", "software_hash": "sw", "config_hash": "cfg",
        }}, "signature": "0" * 64},
        {"payload": {"drone_id": 0, "nonce": "challenge", "measurements": {
            "firmware_hash": "", "software_hash": "sw", "config_hash": "cfg",
        }}, "signature": "0" * 64},
        {"payload": {"drone_id": 0, "nonce": "challenge", "measurements": {
            "firmware_hash": "fw", "software_hash": "sw", "config_hash": "cfg",
        }, "extra": "field"}, "signature": "0" * 64},
        {"payload": {"drone_id": 0, "nonce": "challenge", "measurements": {
            "firmware_hash": "fw", "software_hash": "sw", "config_hash": "cfg",
        }}, "signature": "not-hex"},
        {"payload": {"drone_id": 0, "nonce": "challenge", "measurements": {
            "firmware_hash": "fw", "software_hash": "sw", "config_hash": "cfg",
        }}, "signature": "0" * 64, "extra": "field"},
    ],
)
def test_malformed_reports_are_rejected(report):
    assert not verify_report_signature(report, SIGNING_KEY)


def test_valid_report_signature_is_accepted():
    assert verify_report_signature(valid_report(), SIGNING_KEY)


def test_modified_payload_is_rejected():
    report = deepcopy(valid_report())
    report["payload"]["nonce"] = "different-challenge"

    assert not verify_report_signature(report, SIGNING_KEY)


@pytest.mark.parametrize("signing_key", [b"", "not-bytes", None])
def test_invalid_signing_keys_are_rejected(signing_key):
    assert not verify_report_signature(valid_report(), signing_key)


def test_report_creation_rejects_empty_nonce_and_key():
    measurements = collect_measurements(MeasurementProfile.TRUSTED)

    with pytest.raises(ValueError, match="nonce cannot be empty"):
        create_attestation_report(0, " ", measurements, SIGNING_KEY)

    with pytest.raises(ValueError, match="signing_key must be non-empty bytes"):
        create_attestation_report(0, "challenge", measurements, b"")
