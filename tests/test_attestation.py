
from src.attestation.measurements import collect_measurements
from src.attestation.tpm import create_attestation_report
from src.attestation.verifier import generate_nonce, verify_attestation


# Demo keys: one distinct secret per drone.
# A real TPM implementation would use protected TPM keys.
SIGNING_KEYS = {
    0: b"demo-secret-for-drone-0",
    1: b"demo-secret-for-drone-1",
    2: b"demo-secret-for-drone-2",
}


def test_profile(drone_id: int, profile: str) -> None:
    nonce = generate_nonce()

    measurements = collect_measurements(profile)

    report = create_attestation_report(
        drone_id=drone_id,
        nonce=nonce,
        measurements=measurements,
        signing_key=SIGNING_KEYS[drone_id],
    )

    tier = verify_attestation(
        report=report,
        expected_nonce=nonce,
        signing_keys=SIGNING_KEYS,
    )

    print(f"Drone {drone_id} ({profile}): {tier.value}")


if __name__ == "__main__":
    test_profile(0, "trusted")
    test_profile(1, "degraded")
    test_profile(2, "compromised")
