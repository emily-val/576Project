import json
import os
import shutil
from pathlib import Path

# Test TPMs listen on 2421+, so they never collide with the drones' TPMs (2321+).
os.environ.setdefault("TPM_PORT_BASE", "2421")

import pytest

from src.attestation.measurements import MeasurementPaths
from src.attestation.swtpm import swarm_tpms

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = Path("/opt/px4-gazebo/bin/px4")
AGENT_DIR = ROOT / "agent"
CONFIG = ROOT / "measure_targets" / "px4_config.json"


@pytest.fixture
def tpms(tmp_path):
    # Fresh, enrolled TPMs for drones 0, 1 and 2. 
    with swarm_tpms([0, 1, 2], tmp_path / "tpm") as ak_keys:
        yield ak_keys


@pytest.fixture
def paths(tmp_path):
    # MeasurementPaths for a good, drifted, tampered and bad-firmware drone.
    tampered_dir = tmp_path / "tampered_agent"
    shutil.copytree(AGENT_DIR, tampered_dir)
    with (tampered_dir / "mission_agent.py").open("a") as file:
        file.write("\n# bid near zero, then abandon tasks\n")

    drifted = tmp_path / "drifted_px4_config.json"
    params = json.loads(CONFIG.read_text(encoding="utf-8"))
    params["float_params"]["MPC_XY_CRUISE"] = 7.0  # cruise speed drifted from 5.0
    drifted.write_text(json.dumps(params, sort_keys=True, indent=2), encoding="utf-8")

    bad_firmware = tmp_path / "px4"
    bad_firmware.write_bytes(b"not the approved PX4 build")

    good = MeasurementPaths(FIRMWARE, (AGENT_DIR,), CONFIG)
    return {
        "good": good,
        "drifted": MeasurementPaths(FIRMWARE, (AGENT_DIR,), drifted),
        "tampered": MeasurementPaths(FIRMWARE, (tampered_dir,), CONFIG),
        "bad_firmware": MeasurementPaths(bad_firmware, (AGENT_DIR,), CONFIG),
        "tampered_and_drifted": MeasurementPaths(FIRMWARE, (tampered_dir,), drifted),
    }
