import json
from pathlib import Path

from src.attestation.measurements import Measurements


def load_baseline(path: Path) -> Measurements:
    data = json.loads(path.read_text(encoding="utf-8"))

    return Measurements(
        firmware_hash=data["firmware_hash"],
        software_hash=data["software_hash"],
        config_hash=data["config_hash"],
    )