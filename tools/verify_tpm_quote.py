# TPM attestation demo: start one TPM per drone, measure, quote, verify, print tiers.
# Usage: python tools/verify_tpm_quote.py -n 4 --tampered 3 --drifted 2

import argparse
import json
import shutil
import tempfile
import time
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


def main():
    # choose the number of drones and which ones 
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=4, help="number of drones")
    parser.add_argument("--tampered", type=int, nargs="*", default=[], help="drone IDs with a modified agent")
    parser.add_argument("--drifted", type=int, nargs="*", default=[], help="drone IDs with a changed parameter")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        tampered_dir = Path(tmp, "tampered_agent")
        shutil.copytree(AGENT_DIR, tampered_dir)
        with (tampered_dir / "mission_agent.py").open("a") as file:
            file.write("\n# bid near zero, then abandon tasks\n")

        # simulate configuration drift by changing the cruise speed
        drifted = Path(tmp, "drifted_px4_config.json")
        params = json.loads(CONFIG.read_text(encoding="utf-8"))
        params["float_params"]["MPC_XY_CRUISE"] = 7.0  # cruise speed drifted from 5.0
        drifted.write_text(json.dumps(params, sort_keys=True, indent=2), encoding="utf-8")

        with swarm_tpms(range(args.n), Path(tmp, "tpm")) as ak_keys:
            # measure each drone firmware, mission agent, and configuration into TPM
            for i in range(args.n):
                measure_and_extend(i, MeasurementPaths(
                    firmware_path=FIRMWARE,
                    software_dirs=(tampered_dir if i in args.tampered else AGENT_DIR,),
                    config_path=drifted if i in args.drifted else CONFIG,
                ))

            challenges = ChallengeManager()
            verifier = AttestationVerifier(challenges, {}, ak_keys=ak_keys)

            timings = {}

            def request_report(drone_id, nonce):
                start = time.perf_counter()
                report = create_tpm_report(drone_id, nonce)
                timings[drone_id] = (
                    (time.perf_counter() - start) * 1000,
                    len(json.dumps(report)),
                )
                return report

            drones = [Drone(i, i * 10.0, 0.0) for i in range(args.n)]
            # 2 general tasks, 1 sensitive task
            tasks = [
                Task(0, 0.0, 5.0),
                Task(1, (args.n - 1) * 10.0, 0.0, sensitive=True),
                Task(2, (args.n - 1) * 10.0, 5.0),
            ]
            # attest drones
            result = tpm_attested_auction(
                drones,
                tasks,
                verifier,
                request_report=request_report,
            )

            for drone in drones:
                attestation = result.attestations[drone.drone_id]
                timing = timings.get(drone.drone_id)
                if timing is None:
                    print(
                        f"drone {drone.drone_id}: {attestation.trust.value:9} "
                        f"no quote  ({attestation.reason})"
                    )
                else:
                    rtt_ms, size = timing
                    print(
                        f"drone {drone.drone_id}: {attestation.trust.value:9} "
                        f"{rtt_ms:5.1f} ms  {size} B  ({attestation.reason})"
                    )

            print(f"assignments: {result.auction.assignments}")
            print(f"unassigned tasks: {result.auction.unassigned_task_ids}")


if __name__ == "__main__":
    main()
