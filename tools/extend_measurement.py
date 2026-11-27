import hashlib
import json
import subprocess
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
        software_dirs=(
            ROOT / "src" / "allocator",
            ROOT / "src" / "attestation",
        ),
        config_path=ROOT / "measure_targets" / "px4_config.json",
    )

    measurements = asdict(collect_measurements(paths))

    canonical = json.dumps(
        measurements,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    digest = hashlib.sha256(canonical).hexdigest()

    print("Collected measurements:")
    print(json.dumps(measurements, indent=4, sort_keys=True))
    print(f"\nCombined measurement digest: {digest}")

    command = [
        "tpm2_pcrextend",
        f"16:sha256={digest}",
    ]

    print("\nExtending PCR 16...")
    subprocess.run(command, check=True)

    print("PCR 16 extension successful.")


if __name__ == "__main__":
    main()
