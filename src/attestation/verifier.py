import math
import secrets
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from src.allocator.models import TrustTier
from src.attestation.tpm import is_well_formed_report, verify_report_signature
from src.attestation.baseline import load_baseline
from pathlib import Path

import re
import subprocess

KNOWN_GOOD = load_baseline(
    Path(__file__).resolve().parents[2] / "trusted_baseline.json"
)
TPM_DIR = Path(__file__).resolve().parents[2] / "artifacts" / "tpm"
AK_CONTEXT = TPM_DIR / "ak.ctx"
AK_PUBLIC = TPM_DIR / "ak.pub"


def generate_nonce() -> str:
    """Generate a fresh, unpredictable challenge."""
    return secrets.token_hex(32)


@dataclass(frozen=True)
class Challenge:
    drone_id: int
    nonce: str
    created_at: float
    expires_at: float


class ChallengeManager:
    """Issue and track one-time, expiring attestation challenges."""

    def __init__(self) -> None:
        self._challenges: dict[str, Challenge] = {}
        self._consumed: set[str] = set()
        self._lock = threading.Lock()

    def issue(
        self,
        drone_id: int,
        ttl_seconds: float = 60.0,
        now: float | None = None,
    ) -> Challenge:
        if isinstance(drone_id, bool) or not isinstance(drone_id, int):
            raise ValueError("drone_id must be an integer")
        if (
            isinstance(ttl_seconds, bool)
            or not isinstance(ttl_seconds, (int, float))
            or not math.isfinite(ttl_seconds)
            or ttl_seconds <= 0
        ):
            raise ValueError("ttl_seconds must be a positive finite number")

        created_at = time.monotonic() if now is None else now
        if (
            not isinstance(created_at, (int, float))
            or isinstance(created_at, bool)
            or not math.isfinite(created_at)
        ):
            raise ValueError("now must be a finite number")

        with self._lock:
            expired_nonces = [
                nonce
                for nonce, existing in self._challenges.items()
                if existing.expires_at <= created_at
            ]
            for expired_nonce in expired_nonces:
                del self._challenges[expired_nonce]
                self._consumed.discard(expired_nonce)

            nonce = generate_nonce()
            while nonce in self._challenges:
                nonce = generate_nonce()

            expires_at = created_at + ttl_seconds
            if not math.isfinite(expires_at):
                raise ValueError("challenge expiration must be finite")
            challenge = Challenge(
                drone_id=drone_id,
                nonce=nonce,
                created_at=created_at,
                expires_at=expires_at,
            )
            self._challenges[nonce] = challenge
        return challenge

    def consume(
        self,
        drone_id: int,
        nonce: str,
        now: float | None = None,
    ) -> str | None:
        """Validate a challenge and mark it used; return a rejection reason."""
        if isinstance(drone_id, bool) or not isinstance(drone_id, int):
            return "Invalid drone identity"

        checked_at = time.monotonic() if now is None else now
        if (
            not isinstance(checked_at, (int, float))
            or isinstance(checked_at, bool)
            or not math.isfinite(checked_at)
        ):
            raise ValueError("now must be a finite number")

        if not isinstance(nonce, str):
            return "Unknown challenge"
        with self._lock:
            challenge = self._challenges.get(nonce)
            if challenge is None:
                return "Unknown challenge"
            if challenge.drone_id != drone_id:
                return "Challenge belongs to another drone"
            if checked_at >= challenge.expires_at:
                return "Challenge expired"
            if nonce in self._consumed:
                return "Challenge already consumed"

            self._consumed.add(nonce)
            return None


@dataclass(frozen=True)
class AttestationResult:
    drone_id: int | None
    trust: TrustTier
    reason: str


def verify_identity(drone_id: int, signing_keys: Mapping[int, bytes]) -> bool:
    return drone_id in signing_keys


def verify_measurements(measurements: dict) -> tuple[TrustTier, str]:
    if (
        measurements["firmware_hash"] != KNOWN_GOOD.firmware_hash
        or measurements["software_hash"] != KNOWN_GOOD.software_hash
    ):
        return TrustTier.UNTRUSTED, "Firmware or software measurement mismatch"

    if measurements["config_hash"] != KNOWN_GOOD.config_hash:
        return TrustTier.DEGRADED, "Configuration measurement mismatch"

    return TrustTier.TRUSTED, "Measurements match known-good values"


class AttestationVerifier:
    """Verifier initialized with a validated, immutable drone key registry."""

    def __init__(
        self,
        challenges: ChallengeManager,
        signing_keys: Mapping[int, bytes],
    ) -> None:
        if not isinstance(challenges, ChallengeManager):
            raise TypeError("challenges must be a ChallengeManager")
        if not isinstance(signing_keys, Mapping) or not signing_keys:
            raise ValueError("signing_keys must be a non-empty mapping")
        if any(
            isinstance(drone_id, bool)
            or not isinstance(drone_id, int)
            or not isinstance(key, bytes)
            or not key
            for drone_id, key in signing_keys.items()
        ):
            raise ValueError("signing_keys must map integer drone IDs to non-empty bytes")

        self._challenges = challenges
        self._signing_keys = MappingProxyType(dict(signing_keys))

    def issue_challenge(self, drone_id: int):
        """Issue a fresh TPM verification challenge for a drone."""
        return self._challenges.issue(drone_id)

    def verify_attestation(
        self,
        report: dict,
        now: float | None = None,
    ) -> AttestationResult:
        """Verify a report and return its trust tier with a stable explanation."""
        if not is_well_formed_report(report):
            return AttestationResult(None, TrustTier.UNTRUSTED, "Malformed report")

        payload = report["payload"]
        drone_id = payload["drone_id"]
        if not verify_identity(drone_id, self._signing_keys):
            return AttestationResult(drone_id, TrustTier.UNTRUSTED, "Unknown drone identity")

        if not verify_report_signature(report, self._signing_keys[drone_id]):
            return AttestationResult(drone_id, TrustTier.UNTRUSTED, "Invalid report HMAC")

        nonce = payload["nonce"]
        challenge_error = self._challenges.consume(drone_id, nonce, now=now)
        if challenge_error is not None:
            return AttestationResult(drone_id, TrustTier.UNTRUSTED, challenge_error)

        trust, reason = verify_measurements(payload["measurements"])
        return AttestationResult(drone_id, trust, reason)

    def verify_tpm_attestation(
        self,
        drone_id: int,
        nonce: str,
        expected_pcr: str,
        now: float | None = None,
    ) -> AttestationResult:
        """Verify a TPM quote, challenge, and expected PCR16."""

        if not verify_identity(drone_id, self._signing_keys):
            return AttestationResult(
                drone_id,
                TrustTier.UNTRUSTED,
                "Unknown drone identity",
            )

        if not isinstance(expected_pcr, str) or not re.fullmatch(
            r"[0-9a-fA-F]{64}", expected_pcr
        ):
            return AttestationResult(
                drone_id,
                TrustTier.UNTRUSTED,
                "Invalid expected PCR value",
            )

        challenge_error = self._challenges.consume(
            drone_id, nonce, now=now
        )

        if challenge_error is not None:
            return AttestationResult(
                drone_id,
                TrustTier.UNTRUSTED,
                challenge_error,
            )

        if not AK_CONTEXT.exists() or not AK_PUBLIC.exists():
            return AttestationResult(
                drone_id,
                TrustTier.UNTRUSTED,
                "Missing TPM attestation key artifacts",
            )

        quote_message = TPM_DIR / "quote.msg"
        quote_signature = TPM_DIR / "quote.sig"
        quote_pcrs = TPM_DIR / "quote.pcrs"

        try:
            subprocess.run(
                [
                    "tpm2_quote",
                    "-c", str(AK_CONTEXT),
                    "-l", "sha256:16",
                    "-q", nonce,
                    "-m", str(quote_message),
                    "-s", str(quote_signature),
                    "-o", str(quote_pcrs),
                    "-g", "sha256",
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            result = subprocess.run(
                [
                    "tpm2_checkquote",
                    "-u", str(AK_PUBLIC),
                    "-m", str(quote_message),
                    "-s", str(quote_signature),
                    "-f", str(quote_pcrs),
                    "-g", "sha256",
                    "-q", nonce,
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            output = result.stdout + result.stderr

            match = re.search(
                r"16:\s*0x([0-9a-fA-F]{64})",
                output,
            )

            if not match:
                return AttestationResult(
                    drone_id,
                    TrustTier.UNTRUSTED,
                    "Could not extract quoted PCR16",
                )

            quoted_pcr = match.group(1).lower()

            if quoted_pcr != expected_pcr.lower():
                return AttestationResult(
                    drone_id,
                    TrustTier.UNTRUSTED,
                    "PCR16 mismatch",
                )

            return AttestationResult(
                drone_id,
                TrustTier.TRUSTED,
                "TPM quote verified and PCR16 matches",
            )

        except (subprocess.CalledProcessError, OSError):
            return AttestationResult(
                drone_id,
                TrustTier.UNTRUSTED,
                "TPM quote verification failed",
            )
