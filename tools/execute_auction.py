"""Run TPM attestation + auction, then print a dry-run flight plan."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from src.allocator.coordinator import tpm_attested_auction
from src.allocator.models import Drone, Task
from src.attestation.measurements import MeasurementPaths, measure_and_extend
from src.attestation.swtpm import create_tpm_report, swarm_tpms
from src.attestation.verifier import AttestationVerifier, ChallengeManager


ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = Path("/opt/px4-gazebo/bin/px4")
AGENT_DIR = ROOT / "agent"
CONFIG = ROOT / "measure_targets" / "px4_config.json"


def print_flight_plan(assignments, tasks, drones):
    drone_by_id = {d.drone_id: d for d in drones}
    task_by_id = {t.task_id: t for t in tasks}

    print("\n=== Proposed Flight Plan (DRY RUN) ===")

    for task_id, drone_id in sorted(assignments.items()):
        task = task_by_id[task_id]
        drone = drone_by_id[drone_id]

        print(
            f"Drone {drone_id} -> Task {task_id}: "
            f"auction target=({task.x:.1f}, {task.y:.1f}), "
            f"sensitive={task.sensitive}"
        )

    print("\nNo flight commands issued.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=3)
    parser.add_argument("--tampered", type=int, nargs="*", default=[])
    parser.add_argument("--drifted", type=int, nargs="*", default=[])
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        tampered_dir = Path(tmp, "tampered_agent")
        shutil.copytree(AGENT_DIR, tampered_dir)

        with (tampered_dir / "mission_agent.py").open("a") as file:
            file.write("\n# simulated software modification\n")

        drifted_config = Path(tmp, "drifted_px4_config.json")
        params = json.loads(CONFIG.read_text(encoding="utf-8"))
        params["float_params"]["MPC_XY_CRUISE"] = 7.0
        drifted_config.write_text(
            json.dumps(params, sort_keys=True, indent=2),
            encoding="utf-8",
        )

        with swarm_tpms(range(args.n), Path(tmp, "tpm")) as ak_keys:
            for i in range(args.n):
                measure_and_extend(
                    i,
                    MeasurementPaths(
                        firmware_path=FIRMWARE,
                        software_dirs=(
                            tampered_dir if i in args.tampered else AGENT_DIR,
                        ),
                        config_path=(
                            drifted_config if i in args.drifted else CONFIG
                        ),
                    ),
                )

            challenges = ChallengeManager()
            verifier = AttestationVerifier(
                challenges, {}, ak_keys=ak_keys
            )

            drones = [
                Drone(i, i * 10.0, 0.0)
                for i in range(args.n)
            ]

            tasks = [
                Task(0, 0.0, 5.0),
                Task(1, (args.n - 1) * 10.0, 0.0, sensitive=True),
                Task(2, (args.n - 1) * 10.0, 5.0),
            ]

            result = tpm_attested_auction(
                drones,
                tasks,
                verifier,
                request_report=create_tpm_report,
            )

            print("\n=== Attestation Results ===")
            for drone in drones:
                attestation = result.attestations[drone.drone_id]
                print(
                    f"Drone {drone.drone_id}: "
                    f"{attestation.trust.value} "
                    f"({attestation.reason})"
                )

            print("\n=== Auction Results ===")
            print(f"Assignments (task -> drone): {result.auction.assignments}")
            print(f"Unassigned tasks: {result.auction.unassigned_task_ids}")

            print_flight_plan(
                result.auction.assignments,
                tasks,
                drones,
            )


if __name__ == "__main__":
    main()
