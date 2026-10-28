
import secrets

from src.allocator.models import TrustTier
from src.attestation.measurements import KNOWN_GOOD
from src.attestation.tpm import verify_report_signature


def generate_nonce() -> str:
    """Generate a fresh, unpredictable challenge."""
    return secrets.token_hex(32)


def verify_attestation(
    report: dict,
    expected_nonce: str,
    signing_keys: dict[int, bytes],
) -> TrustTier:
    """
    Verify a drone's report and return its trust tier.

    signing_keys maps drone IDs to their demo shared secrets.
    """
    try:
        payload = report["payload"]
        drone_id = payload["drone_id"]
        measurements = payload["measurements"]

        # Reject unknown drones.
        if drone_id not in signing_keys:
            return TrustTier.UNTRUSTED

        # Reject forged or modified reports.
        if not verify_report_signature(report, signing_keys[drone_id]):
            return TrustTier.UNTRUSTED

        # Reject reports from earlier verification requests.
        if payload["nonce"] != expected_nonce:
            return TrustTier.UNTRUSTED

        # Modified firmware or software means untrusted.
        if (
            measurements["firmware_hash"] != KNOWN_GOOD.firmware_hash
            or measurements["software_hash"] != KNOWN_GOOD.software_hash
        ):
            return TrustTier.UNTRUSTED

        # Known software, but altered configuration: degraded.
        if measurements["config_hash"] != KNOWN_GOOD.config_hash:
            return TrustTier.DEGRADED

        return TrustTier.TRUSTED

    except (KeyError, TypeError, AttributeError):
        # Malformed reports must not be trusted.
        return TrustTier.UNTRUSTED
