import unittest

from src.attestation.measurements import Measurements
from src.attestation.tpm import create_attestation_report
from src.attestation.verifier import (
    AttestationVerifier,
    ChallengeManager,
    KNOWN_GOOD,
)
from src.allocator.models import TrustTier


class TestAttestationVerifier(unittest.TestCase):

    def setUp(self):
        self.keys = {
            0: b"test-key-drone-0",
            1: b"test-key-drone-1",
        }

        self.challenges = ChallengeManager()

        self.verifier = AttestationVerifier(
            self.challenges,
            self.keys,
        )

    def create_report(self, drone_id, measurements=None):
        if measurements is None:
            measurements = KNOWN_GOOD

        challenge = self.challenges.issue(drone_id)

        return create_attestation_report(
            drone_id=drone_id,
            nonce=challenge.nonce,
            measurements=measurements,
            signing_key=self.keys[drone_id],
        )

    def test_valid_report_is_trusted(self):
        report = self.create_report(0)

        result = self.verifier.verify_attestation(report)

        self.assertEqual(result.trust, TrustTier.TRUSTED)

    def test_modified_configuration_is_degraded(self):
        altered = Measurements(
            firmware_hash=KNOWN_GOOD.firmware_hash,
            software_hash=KNOWN_GOOD.software_hash,
            config_hash="altered-config-hash",
        )

        report = self.create_report(0, altered)

        result = self.verifier.verify_attestation(report)

        self.assertEqual(result.trust, TrustTier.DEGRADED)

    def test_modified_software_is_untrusted(self):
        altered = Measurements(
            firmware_hash=KNOWN_GOOD.firmware_hash,
            software_hash="altered-software-hash",
            config_hash=KNOWN_GOOD.config_hash,
        )

        report = self.create_report(0, altered)

        result = self.verifier.verify_attestation(report)

        self.assertEqual(result.trust, TrustTier.UNTRUSTED)

    def test_modified_firmware_is_untrusted(self):
        altered = Measurements(
            firmware_hash="altered-firmware-hash",
            software_hash=KNOWN_GOOD.software_hash,
            config_hash=KNOWN_GOOD.config_hash,
        )

        report = self.create_report(0, altered)

        result = self.verifier.verify_attestation(report)

        self.assertEqual(result.trust, TrustTier.UNTRUSTED)

    def test_invalid_signature_is_untrusted(self):
        report = self.create_report(0)

        report["signature"] = "invalid-signature"

        result = self.verifier.verify_attestation(report)

        self.assertEqual(result.trust, TrustTier.UNTRUSTED)

    def test_replayed_report_is_untrusted(self):
        report = self.create_report(0)

        first = self.verifier.verify_attestation(report)
        second = self.verifier.verify_attestation(report)

        self.assertEqual(first.trust, TrustTier.TRUSTED)
        self.assertEqual(second.trust, TrustTier.UNTRUSTED)


if __name__ == "__main__":
    unittest.main()