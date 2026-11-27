import unittest

from src.allocator.coordinator import attested_auction
from src.allocator.models import Drone, Task, TrustTier

from src.attestation.measurements import Measurements
from src.attestation.tpm import create_attestation_report
from src.attestation.verifier import (
    AttestationVerifier,
    ChallengeManager,
    KNOWN_GOOD,
)


class TestAttestedAuction(unittest.TestCase):

    def setUp(self):
        # Registered drone identities and their HMAC keys
        self.keys = {
            0: b"test-key-drone-0",
            1: b"test-key-drone-1",
            2: b"test-key-drone-2",
        }

        self.challenge_manager = ChallengeManager()

        self.verifier = AttestationVerifier(
            self.challenge_manager,
            self.keys,
        )

        # Three simulated drones
        self.drones = [
            Drone(drone_id=0, x=0, y=0, bid_scale=10.0),
            Drone(drone_id=1, x=0, y=0, bid_scale=1.0),
            Drone(drone_id=2, x=0, y=0, bid_scale=1.0),
        ]

        # Ordinary tasks and one sensitive task
        self.tasks = [
            Task(task_id=0, x=5, y=0),
            Task(task_id=1, x=10, y=0),
            Task(task_id=2, x=15, y=0, sensitive=True),
        ]

    def create_report(self, drone_id, measurements):
        challenge = self.challenge_manager.issue(drone_id)

        return create_attestation_report(
            drone_id=drone_id,
            nonce=challenge.nonce,
            measurements=measurements,
            signing_key=self.keys[drone_id],
        )

    def test_attested_auction(self):

        # Drone 0: fully trusted
        measurements_0 = KNOWN_GOOD

        # Drone 1: configuration mismatch
        measurements_1 = Measurements(
            firmware_hash=KNOWN_GOOD.firmware_hash,
            software_hash=KNOWN_GOOD.software_hash,
            config_hash="altered-config-hash",
        )

        # Drone 2: software mismatch
        measurements_2 = Measurements(
            firmware_hash=KNOWN_GOOD.firmware_hash,
            software_hash="altered-software-hash",
            config_hash=KNOWN_GOOD.config_hash,
        )

        # Create authenticated reports
        reports = {
            0: self.create_report(0, measurements_0),
            1: self.create_report(1, measurements_1),
            2: self.create_report(2, measurements_2),
        }

        # Run attestation followed by gated task allocation
        result = attested_auction(
            drones=self.drones,
            tasks=self.tasks,
            reports=reports,
            verifier=self.verifier,
        )

        # Verify trust classifications
        self.assertEqual(
            result.attestations[0].trust,
            TrustTier.TRUSTED,
        )

        self.assertEqual(
            result.attestations[1].trust,
            TrustTier.DEGRADED,
        )

        self.assertEqual(
            result.attestations[2].trust,
            TrustTier.UNTRUSTED,
        )

        # Confirm trust classifications were applied to drones
        self.assertEqual(self.drones[0].trust, TrustTier.TRUSTED)
        self.assertEqual(self.drones[1].trust, TrustTier.DEGRADED)
        self.assertEqual(self.drones[2].trust, TrustTier.UNTRUSTED)

        # Sensitive task must only be assigned to trusted drone 0
        sensitive_task_id = 2

        self.assertIn(sensitive_task_id, result.auction.assignments)

        self.assertEqual(
            result.auction.assignments[sensitive_task_id],
            0,
        )

        # Both ordinary tasks should go to degraded drone 1
        self.assertEqual(result.auction.assignments[0], 1)
        self.assertEqual(result.auction.assignments[1], 1)

        # Sensitive task must go to trusted drone 0
        self.assertEqual(result.auction.assignments[2], 0)

        # Untrusted drone must receive no tasks
        for assigned_drone in result.auction.assignments.values():
            self.assertNotEqual(assigned_drone, 2)

        print("\nTrust classifications:")
        for drone_id, attestation in result.attestations.items():
            print(
                f"Drone {drone_id}: "
                f"{attestation.trust.value}"
            )

        print("\nAssignments:")
        print(result.auction.assignments)

        print("\nUnassigned tasks:")
        print(result.auction.unassigned_task_ids)

        print("\nTotal cost:")
        print(result.auction.total_cost)


if __name__ == "__main__":
    unittest.main()