import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from src.allocator.auction import AuctionResult, gated_auction
from src.allocator.models import Drone, Task, TrustTier
from src.attestation.swtpm import create_tpm_report
from src.attestation.verifier import AttestationResult, AttestationVerifier


@dataclass(frozen=True)
class AttestedAuctionResult:
    attestations: dict[int, AttestationResult]
    auction: AuctionResult

# Verify the reports and update each drones trust tier before assigning tasks
def attested_auction(
    drones: list[Drone],
    tasks: list[Task],
    reports: Mapping[int, dict],
    verifier: AttestationVerifier,
    now: float | None = None,
) -> AttestedAuctionResult:
    if not isinstance(reports, Mapping):
        raise TypeError("reports must map drone IDs to attestation reports")
    if any(
        isinstance(drone_id, bool) or not isinstance(drone_id, int)
        for drone_id in reports
    ):
        raise ValueError("report keys must be integer drone IDs")
    if len({drone.drone_id for drone in drones}) != len(drones):
        raise ValueError("Drone IDs must be unique.")

    # all dones start untrusted until verified
    for drone in drones:
        drone.trust = TrustTier.UNTRUSTED

    drones_by_id = {drone.drone_id: drone for drone in drones}
    attestations: dict[int, AttestationResult] = {}
    # iterate through each report to verify
    for drone_id, report in reports.items():
        payload = report.get("payload") if isinstance(report, dict) else None
        if (
            isinstance(payload, dict)
            and payload.get("drone_id") is not None
            and payload["drone_id"] != drone_id
        ):
            attestations[drone_id] = AttestationResult(
                drone_id=drone_id,
                trust=TrustTier.UNTRUSTED,
                reason="Report ID does not match report mapping key",
            )
            continue

        result = verifier.verify_attestation(report, now=now)
        attestations[drone_id] = result

        drone = drones_by_id.get(drone_id)
        if drone is not None and result.drone_id == drone_id:
            drone.trust = result.trust

    return AttestedAuctionResult(
        attestations=attestations,
        auction=gated_auction(drones, tasks),
    )

# request and verify TPM quotes before running the gated auction
def tpm_attested_auction(
    drones: list[Drone],
    tasks: list[Task],
    verifier: AttestationVerifier,
    request_report: Callable[[int, str], dict] = create_tpm_report,
    now: float | None = None,
) -> AttestedAuctionResult:

    if len({drone.drone_id for drone in drones}) != len(drones):
        raise ValueError("Drone IDs must be unique.")

    for drone in drones:
        drone.trust = TrustTier.UNTRUSTED

    attestations: dict[int, AttestationResult] = {}

    # attest each drone
    for drone in drones:
        # generate a new challenge with a nonce to prevent replay attack
        challenge = verifier.issue_challenge(drone.drone_id, now=now)
        # request a TPM report using nonce from the challenge
        try:
            report = request_report(drone.drone_id, challenge.nonce)
        except (subprocess.CalledProcessError, OSError):
            attestations[drone.drone_id] = AttestationResult(
                drone.drone_id,
                TrustTier.UNTRUSTED,
                "TPM quote request failed",
            )
            continue

        if not isinstance(report, dict):
            attestations[drone.drone_id] = AttestationResult(
                drone.drone_id,
                TrustTier.UNTRUSTED,
                "Malformed report",
            )
            continue
        if report.get("drone_id") != drone.drone_id:
            attestations[drone.drone_id] = AttestationResult(
                drone.drone_id,
                TrustTier.UNTRUSTED,
                "Report ID does not match requesting drone",
            )
            continue

        result = verifier.verify_tpm_attestation(report, now=now)

        attestations[drone.drone_id] = result
        drone.trust = result.trust
        
    # assign tasks based on trust tiers
    return AttestedAuctionResult(
        attestations=attestations,
        auction=gated_auction(drones, tasks),
    )
