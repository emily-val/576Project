
from attestation.models import (
    AttestationChallenge,
    AttestationReport,
    DroneIdentity,
    SoftwareMeasurement,
    VerificationResult,
    VerificationStatus,
)


def test_drone_identity():
    identity = DroneIdentity(
        drone_id=0,
        public_key_id="drone-0-key",
    )

    assert identity.drone_id == 0
    assert identity.public_key_id == "drone-0-key"


def test_challenge():
    challenge = AttestationChallenge(
        challenge_id="challenge-001",
        drone_id=0,
        nonce=b"example-nonce",
        issued_at=1000.0,
        expires_at=1030.0,
    )

    assert challenge.drone_id == 0
    assert challenge.expires_at > challenge.issued_at


def test_software_measurement():
    measurement = SoftwareMeasurement(
        component="px4-firmware",
        digest_algorithm="sha256",
        digest="a" * 64,
    )

    assert measurement.component == "px4-firmware"
    assert len(measurement.digest) == 64


def test_attestation_report():
    measurement = SoftwareMeasurement(
        component="px4-firmware",
        digest_algorithm="sha256",
        digest="a" * 64,
    )

    report = AttestationReport(
        drone_id=0,
        challenge_id="challenge-001",
        nonce=b"example-nonce",
        measurements=(measurement,),
        signature=b"test-signature",
        public_key_id="drone-0-key",
    )

    assert report.drone_id == 0
    assert report.measurements == (measurement,)


def test_verification_result():
    result = VerificationResult(
        drone_id=0,
        status=VerificationStatus.ACCEPTED,
        reason="All checks passed",
    )

    assert result.accepted is True
