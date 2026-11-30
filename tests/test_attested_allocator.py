"""Tests for the legacy HMAC-report allocator path.

The TPM quote-to-auction integration is covered in test_tpm_attestation.py.
"""

import pytest

from src.allocator.coordinator import attested_auction
from src.allocator.models import Drone, Task, TrustTier
from tests.measurement_profiles import MeasurementProfile, collect_measurements
from src.attestation.tpm import create_attestation_report
from src.attestation.verifier import AttestationVerifier, ChallengeManager


SIGNING_KEYS = {
    0: b"demo-secret-for-drone-0",
    1: b"demo-secret-for-drone-1",
    2: b"demo-secret-for-drone-2",
}


def make_report(
    drone_id: int,
    profile: MeasurementProfile,
    challenges: ChallengeManager,
) -> dict:
    challenge = challenges.issue(drone_id, now=100)
    return create_attestation_report(
        drone_id=drone_id,
        nonce=challenge.nonce,
        measurements=collect_measurements(profile),
        signing_key=SIGNING_KEYS[drone_id],
    )


def test_verified_tiers_drive_gated_task_allocation():
    challenges = ChallengeManager()
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)
    drones = [
        Drone(0, -100.0, 0.0),
        Drone(1, 0.0, 0.0),
        Drone(2, 100.0, 0.0),
    ]
    tasks = [
        Task(0, 1.0, 0.0),
        Task(1, 0.0, 0.0, sensitive=True),
    ]
    reports = {
        0: make_report(0, MeasurementProfile.TRUSTED, challenges),
        1: make_report(1, MeasurementProfile.DEGRADED, challenges),
        2: make_report(2, MeasurementProfile.COMPROMISED, challenges),
    }

    result = attested_auction(drones, tasks, reports, verifier, now=101)

    assert [drone.trust for drone in drones] == [
        TrustTier.TRUSTED,
        TrustTier.DEGRADED,
        TrustTier.UNTRUSTED,
    ]
    assert result.auction.assignments == {0: 1, 1: 0}
    assert result.attestations[0].trust == TrustTier.TRUSTED
    assert result.attestations[1].trust == TrustTier.DEGRADED
    assert result.attestations[2].trust == TrustTier.UNTRUSTED


def test_missing_report_resets_previously_trusted_drone_to_untrusted():
    challenges = ChallengeManager()
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)
    drone = Drone(0, 0.0, 0.0, trust=TrustTier.TRUSTED)
    task = Task(0, 1.0, 0.0, sensitive=True)

    result = attested_auction([drone], [task], {}, verifier, now=101)

    assert drone.trust == TrustTier.UNTRUSTED
    assert result.auction.unassigned_task_ids == [task.task_id]


def test_trusted_report_updates_drone_trust_and_allows_sensitive_task():
    challenges = ChallengeManager()
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)
    drone = Drone(0, 0.0, 0.0)
    report = make_report(0, MeasurementProfile.TRUSTED, challenges)

    result = attested_auction(
        [drone],
        [Task(0, 1.0, 0.0, sensitive=True)],
        {0: report},
        verifier,
        now=101,
    )

    assert result.attestations[0].trust == TrustTier.TRUSTED
    assert drone.trust == TrustTier.TRUSTED
    assert result.auction.assignments == {0: 0}


def test_compromised_drone_cannot_receive_sensitive_task():
    challenges = ChallengeManager()
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)
    drone = Drone(2, 0.0, 0.0)
    report = make_report(2, MeasurementProfile.COMPROMISED, challenges)

    result = attested_auction(
        [drone],
        [Task(0, 1.0, 0.0, sensitive=True)],
        {2: report},
        verifier,
        now=101,
    )

    assert drone.trust == TrustTier.UNTRUSTED
    assert result.auction.unassigned_task_ids == [0]


def test_mismatched_report_identity_is_reported_as_untrusted_keyed_drone():
    challenges = ChallengeManager()
    verifier = AttestationVerifier(challenges, SIGNING_KEYS)
    challenge = challenges.issue(drone_id=1, now=100)
    mismatched_report = create_attestation_report(
        drone_id=1,
        nonce=challenge.nonce,
        measurements=collect_measurements(MeasurementProfile.TRUSTED),
        signing_key=SIGNING_KEYS[1],
    )
    drone = Drone(0, 0.0, 0.0, trust=TrustTier.TRUSTED)

    result = attested_auction(
        [drone],
        [Task(0, 1.0, 0.0, sensitive=True)],
        {0: mismatched_report},
        verifier,
        now=101,
    )

    assert result.attestations[0].drone_id == 0
    assert result.attestations[0].trust == TrustTier.UNTRUSTED
    assert result.attestations[0].reason == "Report ID does not match report mapping key"
    assert drone.trust == TrustTier.UNTRUSTED
    assert result.auction.unassigned_task_ids == [0]

    correctly_keyed_result = verifier.verify_attestation(mismatched_report, now=102)

    assert correctly_keyed_result.drone_id == 1
    assert correctly_keyed_result.trust == TrustTier.TRUSTED


def test_duplicate_drone_ids_cause_error():
    drone_a = Drone(0, 0.0, 0.0)
    drone_b = Drone(0, 1.0, 1.0)

    with pytest.raises(ValueError, match="Drone IDs must be unique"):
        attested_auction(
            [drone_a, drone_b],
            [],
            {},
            AttestationVerifier(ChallengeManager(), SIGNING_KEYS),
        )
