import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path

from src.attestation.swtpm import PCR_CONFIG, PCR_FIRMWARE, PCR_SOFTWARE, extend_pcr


@dataclass(frozen=True)
class Measurements:
    firmware_hash: str
    software_hash: str
    config_hash: str

    def __post_init__(self):
        for name, value in (
            ("firmware_hash", self.firmware_hash),
            ("software_hash", self.software_hash),
            ("config_hash", self.config_hash),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a nonempty string")


@dataclass(frozen=True)
class MeasurementPaths:
    firmware_path: Path
    software_dirs: tuple[Path, ...]
    config_path: Path


def hash_file(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(path)

    if not path.is_file():
        raise ValueError(f"Not a file: {path}")

    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(4096), b""):
            digest.update(chunk)

    return digest.hexdigest()


def hash_software(directories: tuple[Path, ...]) -> str:
    digest = hashlib.sha256()

    files = []

    for directory in directories:
        if not directory.exists():
            raise FileNotFoundError(directory)

        # Hash paths relative to their directory, so the result does not
        # depend on where the repo is checked out.
        files.extend(
            (path.relative_to(directory).as_posix(), path)
            for path in directory.rglob("*.py")
            if path.is_file()
        )

    files = sorted(set(files))

    if not files:
        raise ValueError("No Python source files found")

    for relative_path, path in files:
        digest.update(relative_path.encode("utf-8"))
        digest.update(b"\0")

        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(4096), b""):
                digest.update(chunk)

        digest.update(b"\0")

    return digest.hexdigest()


def collect_measurements(paths: MeasurementPaths) -> Measurements:
    return Measurements(
        firmware_hash=hash_file(paths.firmware_path),
        software_hash=hash_software(paths.software_dirs),
        config_hash=hash_file(paths.config_path),
    )

def measurements_to_dict(measurements: Measurements) -> dict:
    return asdict(measurements)


def expected_pcr(digest_hex: str) -> str:
    # runs at ground station
    return hashlib.sha256(bytes(32) + bytes.fromhex(digest_hex)).hexdigest()


def measure_and_extend(drone_id: int, paths: MeasurementPaths) -> Measurements:
    # Drone side, at launch: record each measurement in its own PCR of this drone's TPM, before the agent runs
    # Call once per TPM start
    measurements = collect_measurements(paths)
    extend_pcr(drone_id, PCR_SOFTWARE, measurements.software_hash)
    extend_pcr(drone_id, PCR_CONFIG, measurements.config_hash)
    extend_pcr(drone_id, PCR_FIRMWARE, measurements.firmware_hash)
    return measurements
