import pytest

from src.allocator.models import TrustTier
from src.attestation.measurements import Measurements
from src.attestation.verifier import KNOWN_GOOD
from tests.measurement_profiles import MeasurementProfile, collect_measurements
from src.attestation.tpm import create_attestation_report
from src.attestation.verifier import (
    AttestationResult,
    AttestationVerifier,
    ChallengeManager,
)


# Demo keys: one distinct secret per drone.
# A real TPM implementation would use protected TPM keys.
SIGNING_KEYS = {
    0: b"demo-secret-for-drone-0",
    1: b"demo-secret-for-drone-1",
    2: b"demo-secret-for-drone-2",
}


def create_report(drone_id: int, profile: MeasurementProfile, nonce: str) -> dict:
    return create_attestation_report(
        drone_id=drone_id,
        nonce=nonce,
        measurements=collect_measurements(profile),
        signing_key=SIGNING_KEYS[drone_id],
    )


def run_profile(drone_id: int, profile: MeasurementProfile) -> AttestationResult:
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=drone_id, now=100)
    report = create_report(drone_id, profile, challenge.nonce)
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)
    return verifier.verify_attestation(report, now=101)


def test_trusted_drone():
    assert run_profile(0, MeasurementProfile.TRUSTED) == AttestationResult(
        0,
        TrustTier.TRUSTED,
        "Measurements match known-good values",
    )


def test_degraded_drone():
    assert run_profile(1, MeasurementProfile.DEGRADED) == AttestationResult(
        1,
        TrustTier.DEGRADED,
        "Configuration measurement mismatch",
    )


def test_compromised_drone():
    assert run_profile(2, MeasurementProfile.COMPROMISED) == AttestationResult(
        2,
        TrustTier.UNTRUSTED,
        "Firmware or software measurement mismatch",
    )


def test_consumed_challenge_rejects_replayed_report():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, now=100)
    report = create_report(0, MeasurementProfile.TRUSTED, challenge.nonce)
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)

    first_result = verifier.verify_attestation(report, now=101)
    replay_result = verifier.verify_attestation(report, now=102)

    assert first_result.trust == TrustTier.TRUSTED
    assert replay_result.trust == TrustTier.UNTRUSTED
    assert replay_result.reason == "Challenge already consumed"


def test_challenge_is_rejected_exactly_at_expiration():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, ttl_seconds=10, now=100)
    report = create_report(0, MeasurementProfile.TRUSTED, challenge.nonce)

    result = AttestationVerifier(challenges, SIGNING_KEYS).verify_attestation(
        report,
        now=110,
    )

    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Challenge expired"


def test_challenge_is_bound_to_its_drone():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, now=100)
    report = create_report(1, MeasurementProfile.TRUSTED, challenge.nonce)

    result = AttestationVerifier(challenges, SIGNING_KEYS).verify_attestation(
        report,
        now=101,
    )

    assert result.drone_id == 1
    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Challenge belongs to another drone"


def test_challenge_cannot_be_consumed_by_another_drone():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, now=100)

    assert (
        challenges.consume(drone_id=1, nonce=challenge.nonce, now=101)
        == "Challenge belongs to another drone"
    )
    assert challenges.consume(drone_id=0, nonce=challenge.nonce, now=101) is None


def test_unknown_challenge_is_rejected():
    challenges = ChallengeManager()
    report = create_report(0, MeasurementProfile.TRUSTED, "unissued-challenge")

    result = AttestationVerifier(challenges, SIGNING_KEYS).verify_attestation(
        report,
        now=101,
    )

    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Unknown challenge"


def test_report_with_wrong_nonce_cannot_consume_existing_challenge():
    challenges = ChallengeManager()
    issued_challenge = challenges.issue(drone_id=0, now=100)
    wrong_nonce_report = create_report(
        0,
        MeasurementProfile.TRUSTED,
        "different-but-validly-authenticated-nonce",
    )
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)

    wrong_nonce_result = verifier.verify_attestation(wrong_nonce_report, now=101)

    valid_report = create_report(0, MeasurementProfile.TRUSTED, issued_challenge.nonce)
    valid_result = verifier.verify_attestation(valid_report, now=102)

    assert wrong_nonce_result.trust == TrustTier.UNTRUSTED
    assert wrong_nonce_result.reason == "Unknown challenge"
    assert valid_result.trust == TrustTier.TRUSTED


def test_invalid_hmac_is_rejected_with_reason():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, now=100)
    report = create_report(0, MeasurementProfile.TRUSTED, challenge.nonce)
    report["signature"] = "0" * 64

    result = AttestationVerifier(challenges, SIGNING_KEYS).verify_attestation(
        report,
        now=101,
    )

    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Invalid report HMAC"


def test_invalid_hmac_does_not_consume_challenge():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, now=100)
    valid_report = create_report(0, MeasurementProfile.TRUSTED, challenge.nonce)
    invalid_report = {
        **valid_report,
        "signature": "0" * 64,
    }
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)

    invalid_result = verifier.verify_attestation(invalid_report, now=101)
    valid_result = verifier.verify_attestation(valid_report, now=102)

    assert invalid_result.trust == TrustTier.UNTRUSTED
    assert invalid_result.reason == "Invalid report HMAC"
    assert valid_result.trust == TrustTier.TRUSTED


def test_modified_report_contents_are_rejected():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, now=100)
    report = create_report(0, MeasurementProfile.TRUSTED, challenge.nonce)
    report["payload"]["measurements"]["software_hash"] = "modified-after-authentication"

    result = AttestationVerifier(challenges, SIGNING_KEYS).verify_attestation(
        report,
        now=101,
    )

    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Invalid report HMAC"


def test_firmware_measurement_mismatch_is_rejected():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, now=100)
    measurements = Measurements(
        firmware_hash="modified-firmware",
        software_hash=KNOWN_GOOD.software_hash,
        config_hash=KNOWN_GOOD.config_hash,
    )
    report = create_attestation_report(
        drone_id=0,
        nonce=challenge.nonce,
        measurements=measurements,
        signing_key=SIGNING_KEYS[0],
    )

    result = AttestationVerifier(challenges, SIGNING_KEYS).verify_attestation(
        report,
        now=101,
    )

    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Firmware or software measurement mismatch"


def test_software_mismatch_takes_precedence_over_configuration_mismatch():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=0, now=100)
    measurements = Measurements(
        firmware_hash=KNOWN_GOOD.firmware_hash,
        software_hash="modified-software",
        config_hash="modified-config",
    )
    report = create_attestation_report(
        drone_id=0,
        nonce=challenge.nonce,
        measurements=measurements,
        signing_key=SIGNING_KEYS[0],
    )

    result = AttestationVerifier(challenges, SIGNING_KEYS).verify_attestation(
        report,
        now=101,
    )

    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Firmware or software measurement mismatch"


def test_unknown_drone_is_rejected_with_reason():
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=3, now=100)
    unknown_drone_keys = {**SIGNING_KEYS, 3: b"demo-secret-for-drone-3"}
    report = create_attestation_report(
        drone_id=3,
        nonce=challenge.nonce,
        measurements=collect_measurements(MeasurementProfile.TRUSTED),
        signing_key=unknown_drone_keys[3],
    )

    result = AttestationVerifier(challenges, SIGNING_KEYS).verify_attestation(
        report,
        now=101,
    )

    assert result.drone_id == 3
    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Unknown drone identity"


@pytest.mark.parametrize("report", [None, {}, {"payload": []}, {"payload": {"drone_id": True}}])
def test_malformed_report_is_rejected_with_reason(report):
    result = AttestationVerifier(
        ChallengeManager(),
        SIGNING_KEYS,
    ).verify_attestation(report)

    assert result.drone_id is None
    assert result.trust == TrustTier.UNTRUSTED
    assert result.reason == "Malformed report"


@pytest.mark.parametrize(
    ("drone_id", "ttl_seconds"),
    [(True, 1), (0, 0), (0, float("inf"))],
)
def test_challenge_manager_rejects_invalid_issue_parameters(drone_id, ttl_seconds):
    with pytest.raises(ValueError):
        ChallengeManager().issue(drone_id, ttl_seconds)


@pytest.mark.parametrize("drone_id", [True, "0"])
def test_challenge_manager_rejects_invalid_consume_identity(drone_id):
    challenges = ChallengeManager()
    challenge = challenges.issue(drone_id=1, now=100)

    assert challenges.consume(drone_id, challenge.nonce, now=101) == "Invalid drone identity"
    assert challenges.consume(1, challenge.nonce, now=101) is None


@pytest.mark.parametrize(
    "signing_keys",
    [
        None,
        {},
        {True: b"key"},
        {"0": b"key"},
        {0: b""},
        {0: "key"},
    ],
)
def test_verifier_rejects_invalid_signing_key_registry(signing_keys):
    with pytest.raises(ValueError, match="signing_keys"):
        AttestationVerifier(ChallengeManager(), signing_keys)


def test_verifier_copies_signing_key_registry_at_initialization():
    keys = {0: b"valid-key"}
    challenges = ChallengeManager()
    verifier = AttestationVerifier(challenges, keys)
    keys[0] = b"changed-key"

    challenge = challenges.issue(0, now=100)
    report = create_attestation_report(
        drone_id=0,
        nonce=challenge.nonce,
        measurements=collect_measurements(MeasurementProfile.TRUSTED),
        signing_key=b"valid-key",
    )

    result = verifier.verify_attestation(report, now=101)

    assert result.trust == TrustTier.TRUSTED
