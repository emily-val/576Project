"""Simulated TPM-style report authentication using shared-key HMAC-SHA256.
This prototype does not create TPM quotes or asymmetric digital signatures.
"""

import hashlib
import hmac
import json

from src.attestation.measurements import Measurements, measurements_to_dict

_PAYLOAD_FIELDS = {"drone_id", "nonce", "measurements"}
_MEASUREMENT_FIELDS = {"firmware_hash", "software_hash", "config_hash"}
_REPORT_FIELDS = {"payload", "signature"}


def canonical_json(data: dict) -> bytes:
    """Serialize report data consistently for HMAC creation and verification."""
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def create_attestation_report(
    drone_id: int,
    nonce: str,
    measurements: Measurements,
    signing_key: bytes,
) -> dict:
    """
    Create a report and authenticate its contents.

    The HMAC shared secret is a simulation placeholder, not a TPM-protected key.
    """
    if isinstance(drone_id, bool) or not isinstance(drone_id, int):
        raise ValueError("drone_id must be an integer")
    if not isinstance(nonce, str) or not nonce.strip():
        raise ValueError("nonce cannot be empty")
    if not isinstance(measurements, Measurements):
        raise TypeError("measurements must be a Measurements instance")
    if not isinstance(signing_key, bytes) or not signing_key:
        raise ValueError("signing_key must be non-empty bytes")

    payload = {
        "drone_id": drone_id,
        "nonce": nonce,
        "measurements": measurements_to_dict(measurements),
    }

    signature = hmac.new(
        signing_key,
        canonical_json(payload),
        hashlib.sha256,
    ).hexdigest()

    return {
        "payload": payload,
        "signature": signature,
    }


def is_well_formed_report(report: object) -> bool:
    """Check that a report has the exact schema and valid field types."""
    if not isinstance(report, dict) or set(report) != _REPORT_FIELDS:
        return False

    payload = report["payload"]
    signature = report["signature"]
    if not isinstance(payload, dict) or set(payload) != _PAYLOAD_FIELDS:
        return False
    if isinstance(payload["drone_id"], bool) or not isinstance(payload["drone_id"], int):
        return False
    if not isinstance(payload["nonce"], str) or not payload["nonce"].strip():
        return False

    measurements = payload["measurements"]
    if not isinstance(measurements, dict) or set(measurements) != _MEASUREMENT_FIELDS:
        return False
    if any(
        not isinstance(value, str) or not value.strip()
        for value in measurements.values()
    ):
        return False

    if (
        not isinstance(signature, str)
        or len(signature) != hashlib.sha256().digest_size * 2
        or any(character not in "0123456789abcdef" for character in signature)
    ):
        return False

    return True


def verify_report_signature(report: dict, signing_key: bytes) -> bool:
    """Return whether a well-formed report has a valid simulated HMAC."""
    if (
        not is_well_formed_report(report)
        or not isinstance(signing_key, bytes)
        or not signing_key
    ):
        return False

    expected_signature = hmac.new(
        signing_key,
        canonical_json(report["payload"]),
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected_signature, report["signature"])
