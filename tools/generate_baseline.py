import json
from dataclasses import asdict
from pathlib import Path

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

    baseline_path.write_text(
        json.dumps(asdict(measurements), indent=4, sort_keys=True),
        encoding="utf-8",
    )

    print("Trusted baseline generated:")
    print(json.dumps(asdict(measurements), indent=4))


if __name__ == "__main__":
    main()