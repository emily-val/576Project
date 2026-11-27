from pathlib import Path

from src.attestation.measurements import MeasurementPaths, collect_measurements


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

    measurements = collect_measurements(paths)

    print("Firmware hash:", measurements.firmware_hash)
    print("Software hash:", measurements.software_hash)
    print("Configuration hash:", measurements.config_hash)

    print("\nMeasurement collection successful.")


if __name__ == "__main__":
    main()
    