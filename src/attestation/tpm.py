
import hashlib
import hmac
import json

from src.attestation.measurements import Measurements, measurements_to_dict


def canonical_json(data: dict) -> bytes:
    """Serialize data consistently so signing and verification agree."""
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

    In this prototype, signing_key is a simulated TPM secret.
    """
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


def verify_report_signature(report: dict, signing_key: bytes) -> bool:
    """Return True only if the report's signature is valid."""
    expected_signature = hmac.new(
        signing_key,
        canonical_json(report["payload"]),
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(
        expected_signature,
        report.get("signature", ""),
    )
