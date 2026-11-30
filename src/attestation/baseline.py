import json
from pathlib import Path

from src.attestation.measurements import Measurements


def load_approved_firmware(path: Path) -> tuple[str, ...]:
    # Every approved PX4 build. The PX4 binary differs between x86 and ARM
    # (Apple silicon) images, so each machine's build is listed.
    data = json.loads(path.read_text(encoding="utf-8"))

    firmware = data.get("firmware_hashes", data.get("firmware_hash"))
    if isinstance(firmware, str):
        firmware = [firmware]

    return tuple(firmware)


def load_baseline(path: Path) -> Measurements:
    data = json.loads(path.read_text(encoding="utf-8"))

    return Measurements(
        # The first approved build stands in for "the" firmware hash in the
        # simulated HMAC reports. The TPM path checks all of them.
        firmware_hash=load_approved_firmware(path)[0],
        software_hash=data["software_hash"],
        config_hash=data["config_hash"],
    )
