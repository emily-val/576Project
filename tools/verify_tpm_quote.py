import hashlib
import secrets
import subprocess
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TPM_DIR = ROOT / "artifacts" / "tpm"

AK_CONTEXT = TPM_DIR / "ak.ctx"
AK_PUBLIC = TPM_DIR / "ak.pub"

QUOTE_MESSAGE = TPM_DIR / "quote.msg"
QUOTE_SIGNATURE = TPM_DIR / "quote.sig"
QUOTE_PCRS = TPM_DIR / "quote.pcrs"

APPROVED_DIGEST = (
    "594b8643d7ec8ad52015af7917d746a2dd4fab2478e184e92650e0deec7221dd"
)


def run_command(command):
    print(f"\nRunning: {' '.join(map(str, command))}")
    return subprocess.run(command, check=True)


def calculate_expected_pcr():
    initial_pcr = bytes(32)
    measurement_digest = bytes.fromhex(APPROVED_DIGEST)

    return hashlib.sha256(
        initial_pcr + measurement_digest
    ).hexdigest()


def main():
    if not AK_CONTEXT.exists():
        raise FileNotFoundError(AK_CONTEXT)

    if not AK_PUBLIC.exists():
        raise FileNotFoundError(AK_PUBLIC)

    expected_pcr = calculate_expected_pcr()

    print("Expected PCR16:")
    print(expected_pcr)

    nonce = secrets.token_hex(32)

    print("\nGenerated fresh nonce:")
    print(nonce)

    run_command([
        "tpm2_quote",
        "-c", str(AK_CONTEXT),
        "-l", "sha256:16",
        "-q", nonce,
        "-m", str(QUOTE_MESSAGE),
        "-s", str(QUOTE_SIGNATURE),
        "-o", str(QUOTE_PCRS),
        "-g", "sha256",
    ])

    command = [
        "tpm2_checkquote",
        "-u", str(AK_PUBLIC),
        "-m", str(QUOTE_MESSAGE),
        "-s", str(QUOTE_SIGNATURE),
        "-f", str(QUOTE_PCRS),
        "-g", "sha256",
        "-q", nonce,
    ]

    print(f"\nRunning: {' '.join(command)}")

    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
    )

    checkquote_output = result.stdout + result.stderr
    print(checkquote_output)

    match = re.search(
        r"16:\s*0x([0-9a-fA-F]{64})",
        checkquote_output,
    )

    if not match:
        raise ValueError("Could not extract PCR16 from checkquote output.")

    quoted_pcr = match.group(1).lower()

    print("\nQuoted PCR16:")
    print(quoted_pcr)

    if quoted_pcr != expected_pcr:
        raise SystemExit(
            "\nFAIL: Quoted PCR16 does not match the approved value."
        )

    print("\n======================================")
    print(" TPM ATTESTATION VERIFIED")
    print("======================================")
    print("Quote signature verified.")
    print("Nonce verified.")
    print("Quoted PCR16 matches approved measurement.")


if __name__ == "__main__":
    main()
    