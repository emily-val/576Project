import base64
import subprocess
from pathlib import Path

import pytest

from src.allocator.coordinator import tpm_attested_auction
from src.allocator.models import Drone, Task, TrustTier
from src.attestation.measurements import (
    collect_measurements,
    expected_pcr,
    hash_software,
    measure_and_extend,
)
from src.attestation.swtpm import PCR_CONFIG, PCR_FIRMWARE, PCR_SOFTWARE, create_tpm_report, extend_pcr
from src.attestation.verifier import APPROVED_FIRMWARE, KNOWN_GOOD, AttestationVerifier, ChallengeManager


@pytest.fixture
def challenges():
    return ChallengeManager()


@pytest.fixture
def verifier(challenges, tpms):
    return AttestationVerifier(challenges, {}, ak_keys=tpms)


def attest(drone_id, verifier, now=101):
    challenge = verifier.issue_challenge(drone_id, now=100)
    report = create_tpm_report(drone_id, challenge.nonce)
    return verifier.verify_tpm_attestation(report, now=now)


def test_baseline_matches_known_good_files(paths):
    # Fails if the agent or PX4 params changed without re-running
    # tools/generate_baseline.py.
    measurements = collect_measurements(paths["good"])
    assert measurements.software_hash == KNOWN_GOOD.software_hash
    assert measurements.config_hash == KNOWN_GOOD.config_hash
    # Fails on a new machine type until generate_baseline.py adds its PX4 build.
    assert measurements.firmware_hash in APPROVED_FIRMWARE




def test_software_hash_does_not_depend_on_checkout_location(tmp_path, paths):
    copy = tmp_path / "elsewhere" / "agent"
    copy.parent.mkdir()
    copy.symlink_to(paths["good"].software_dirs[0], target_is_directory=True)
    assert hash_software((copy,)) == KNOWN_GOOD.software_hash


def test_valid_quote_is_trusted(paths, verifier):
    measure_and_extend(0, paths["good"])
    assert attest(0, verifier).trust == TrustTier.TRUSTED


def test_drifted_config_is_degraded(paths, verifier):
    measure_and_extend(0, paths["drifted"])
    result = attest(0, verifier)
    assert result.trust == TrustTier.DEGRADED
    assert result.reason == "Configuration measurement mismatch"


def test_tampered_agent_is_untrusted(paths, verifier):
    measure_and_extend(0, paths["tampered"])
    assert attest(0, verifier).trust == TrustTier.UNTRUSTED


def test_tampered_agent_outranks_drift(paths, verifier):
    measure_and_extend(0, paths["tampered_and_drifted"])
    assert attest(0, verifier).trust == TrustTier.UNTRUSTED


def test_bad_firmware_is_untrusted(paths, verifier):
    measure_and_extend(0, paths["bad_firmware"])
    assert attest(0, verifier).trust == TrustTier.UNTRUSTED


def test_unmeasured_drone_is_untrusted(verifier):
    assert attest(0, verifier).trust == TrustTier.UNTRUSTED


def test_tampered_agent_cannot_extend_its_way_back_to_good(paths, verifier):
    # A PCR can only be extended, so the bad measurement stays in it.
    measure_and_extend(0, paths["tampered"])
    extend_pcr(0, PCR_SOFTWARE, KNOWN_GOOD.software_hash)
    assert attest(0, verifier).trust == TrustTier.UNTRUSTED


def test_replayed_quote_is_untrusted(paths, verifier):
    measure_and_extend(0, paths["good"])
    challenge = verifier.issue_challenge(0, now=100)
    report = create_tpm_report(0, challenge.nonce)
    assert verifier.verify_tpm_attestation(report, now=101).trust == TrustTier.TRUSTED
    second = verifier.verify_tpm_attestation(report, now=102)
    assert second.trust == TrustTier.UNTRUSTED
    assert second.reason == "Challenge already consumed"


def test_nonce_never_issued_is_untrusted(paths, verifier):
    measure_and_extend(0, paths["good"])
    report = create_tpm_report(0, "ab" * 32)
    assert verifier.verify_tpm_attestation(report, now=101).reason == "Unknown challenge"


def test_nonce_swapped_after_quoting_is_untrusted(paths, challenges, verifier):
    measure_and_extend(0, paths["good"])
    quoted = verifier.issue_challenge(0, now=100)
    other = verifier.issue_challenge(0, now=100)
    report = create_tpm_report(0, quoted.nonce)
    report["nonce"] = other.nonce
    assert verifier.verify_tpm_attestation(report, now=101).reason == "TPM quote verification failed"
    # The failed attempt must not use up the other challenge.
    assert challenges.consume(0, other.nonce, now=101) is None


def test_quote_from_another_drones_tpm_is_untrusted(paths, verifier):
    measure_and_extend(1, paths["good"])
    challenge = verifier.issue_challenge(0, now=100)
    report = create_tpm_report(1, challenge.nonce)
    report["drone_id"] = 0
    assert verifier.verify_tpm_attestation(report, now=101).reason == "TPM quote verification failed"


def test_edited_pcr_values_are_untrusted(paths, verifier):
    # The tampered drone swaps its real PCR 8 value for the known-good one.
    measure_and_extend(0, paths["tampered"])
    challenge = verifier.issue_challenge(0, now=100)
    report = create_tpm_report(0, challenge.nonce)
    bad = bytes.fromhex(expected_pcr(collect_measurements(paths["tampered"]).software_hash))
    good = bytes.fromhex(expected_pcr(KNOWN_GOOD.software_hash))
    pcrs = base64.b64decode(report["quote"]["pcrs"])
    assert bad in pcrs
    report["quote"]["pcrs"] = base64.b64encode(pcrs.replace(bad, good)).decode()
    assert verifier.verify_tpm_attestation(report, now=101).reason == "TPM quote verification failed"


def test_unknown_drone_is_untrusted(paths, verifier):
    measure_and_extend(0, paths["good"])
    challenge = verifier.issue_challenge(0, now=100)
    report = create_tpm_report(0, challenge.nonce)
    report["drone_id"] = 7
    assert verifier.verify_tpm_attestation(report, now=101).reason == "Unknown drone identity"


@pytest.mark.parametrize(
    "report",
    [
        None,
        {},
        {"drone_id": 0, "nonce": "ab"},
        {"drone_id": 0, "nonce": "-q", "quote": {"msg": "", "sig": "", "pcrs": ""}},
    ],
)
def test_malformed_report_is_untrusted(report, verifier):
    assert verifier.verify_tpm_attestation(report, now=101).reason == "Malformed report"


@pytest.fixture
def drones():
    return [
        Drone(drone_id=0, x=0, y=0, bid_scale=10.0),
        Drone(drone_id=1, x=0, y=0, bid_scale=1.0),
        Drone(drone_id=2, x=0, y=0, bid_scale=1.0),
    ]


@pytest.fixture
def tasks():
    return [
        Task(task_id=0, x=5, y=0),
        Task(task_id=1, x=10, y=0),
        Task(task_id=2, x=15, y=0, sensitive=True),
    ]


def test_tpm_attested_auction_gives_each_drone_its_own_tier(paths, verifier, drones, tasks):
    measure_and_extend(0, paths["good"])
    measure_and_extend(1, paths["drifted"])
    measure_and_extend(2, paths["tampered"])

    result = tpm_attested_auction(drones, tasks, verifier)

    assert [drone.trust for drone in drones] == [
        TrustTier.TRUSTED,
        TrustTier.DEGRADED,
        TrustTier.UNTRUSTED,
    ]
    # Ordinary tasks go to degraded drone 1; the sensitive task only to drone 0.
    assert result.auction.assignments == {0: 1, 1: 1, 2: 0}


def test_drone_that_does_not_answer_is_untrusted(paths, verifier, drones, tasks):
    for drone in drones:
        measure_and_extend(drone.drone_id, paths["good"])

    def request_report(drone_id, nonce):
        if drone_id == 1:
            raise subprocess.CalledProcessError(1, "tpm2_quote")
        return create_tpm_report(drone_id, nonce)

    result = tpm_attested_auction(drones, tasks, verifier, request_report=request_report)

    assert drones[1].trust == TrustTier.UNTRUSTED
    assert drones[0].trust == TrustTier.TRUSTED
    assert result.attestations[1].reason == "TPM quote request failed"
    assert 1 not in result.auction.assignments.values()


def test_tpm_auction_reports_quote_request_failure_without_tpm_process():
    drone = Drone(0, 0, 0, trust=TrustTier.TRUSTED)
    verifier = AttestationVerifier(
        ChallengeManager(),
        {},
        ak_keys={0: Path("unused-ak.pem")},
    )

    def request_report(drone_id, nonce):
        raise subprocess.CalledProcessError(1, "tpm2_quote")

    result = tpm_attested_auction(
        [drone],
        [Task(0, 1, 0, sensitive=True)],
        verifier,
        request_report=request_report,
    )

    assert drone.trust == TrustTier.UNTRUSTED
    assert result.attestations[0].reason == "TPM quote request failed"
    assert result.auction.unassigned_task_ids == [0]
