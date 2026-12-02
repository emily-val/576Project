import json
from pathlib import Path

from src.attestation.baseline import load_approved_firmware
from src.attestation.measurements import (
    MeasurementPaths,
    collect_measurements,
)


ROOT = Path(__file__).resolve().parents[1]


def main():
    paths = MeasurementPaths(
        firmware_path=Path("/opt/px4-gazebo/bin/px4"),
        # The drone's mission agent: the code the tampering attack modifies.
        software_dirs=(ROOT / "agent",),
        config_path=ROOT / "measure_targets" / "px4_config.json",
    )

    measurements = collect_measurements(paths)

    baseline_path = ROOT / "trusted_baseline.json"

    firmware_hashes = []
    if baseline_path.exists():
        firmware_hashes = list(load_approved_firmware(baseline_path))
    if measurements.firmware_hash not in firmware_hashes:
        firmware_hashes.append(measurements.firmware_hash)

    baseline = {
        "config_hash": measurements.config_hash,
        "firmware_hashes": firmware_hashes,
        "software_hash": measurements.software_hash,
    }

    baseline_path.write_text(
        json.dumps(baseline, indent=4, sort_keys=True),
        encoding="utf-8",
    )

    print("Trusted baseline generated:")
    print(json.dumps(baseline, indent=4))


if __name__ == "__main__":
    main()