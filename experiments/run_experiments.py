"""Experiments evaluate attestation-based task allocation using real TPM quotes for each drone.

For each experiment run, every drone has its own software TPM (swtpm) that records measurements of its mission agent 
and flight parameters. Some drones have a tampered mission agent, while others have modified flight parameters. 
Each drone is assigned a trust tier based on its verified TPM quote.  Three allocation policies are compared
using the same trust tiers: baseline (no trust checks), strict exclusion (when degraded drones are present), and 
tiered allocation (task assignment based on trust levels).

Wwe simulate malicious behavior by having tampered drones submit near-zero bids and abandon any tasks they are assigned
Mission completion time is estimated based on the longest route at cruise speed.

Run in the container:  python experiments/run_experiments.py
"""
import argparse
import csv
import json
import random
import shutil
import tempfile
import time
from math import hypot
from pathlib import Path

from src.allocator.auction import baseline_auction, strict_auction
from src.allocator.coordinator import tpm_attested_auction
from src.allocator.models import Drone, Task, TrustTier
from src.attestation.measurements import MeasurementPaths, measure_and_extend
from src.attestation.swtpm import create_tpm_report, swarm_tpms
from src.attestation.verifier import AttestationVerifier, ChallengeManager


ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = Path("/opt/px4-gazebo/bin/px4")
AGENT_DIR = ROOT / "agent"
CONFIG = ROOT / "measure_targets" / "px4_config.json"

NUM_DRONES = 8
CRUISE_SPEED = 5.0          # m/s, MPC_XY_CRUISE in px4_config.json
TAMPERED_BID_SCALE = 0.01   # a tampered drone bids 1% of its real cost

# (drifted, tampered) out of 8 drones.
SERIES_A = [(0, tampered) for tampered in (0, 2, 4, 6, 8)]
SERIES_B = [(k, k) for k in (1, 2, 3, 4)]

# 20 survey cells on a 5 x 4 grid, 10 m apart. These 5 (the restricted
# zone in the far corner) are sensitive, at fixed positions.
SENSITIVE_CELLS = {(20, 40), (30, 30), (30, 40), (40, 30), (40, 40)}


def create_tasks():
    tasks = []
    for y in (10, 20, 30, 40):
        for x in (0, 10, 20, 30, 40):
            tasks.append(Task(
                task_id=len(tasks),
                x=x,
                y=y,
                sensitive=(x, y) in SENSITIVE_CELLS,
            ))
    return tasks


def create_scenario(num_drifted, num_tampered, seed):
    # Pick which drones are tampered and which are drifted. The same seed
    # gives the same drones for every policy.
    rng = random.Random(seed)

    drone_ids = list(range(NUM_DRONES))
    rng.shuffle(drone_ids)

    roles = {drone_id: "good" for drone_id in range(NUM_DRONES)}
    for drone_id in drone_ids[:num_tampered]:
        roles[drone_id] = "tampered"
    for drone_id in drone_ids[num_tampered:num_tampered + num_drifted]:
        roles[drone_id] = "drifted"

    drones = []
    for drone_id in range(NUM_DRONES):
        if roles[drone_id] == "tampered":
            bid_scale = TAMPERED_BID_SCALE
        else:
            bid_scale = 1.0

        drones.append(Drone(
            drone_id=drone_id,
            x=drone_id * 5,
            y=0,
            bid_scale=bid_scale,
        ))

    return drones, create_tasks(), roles


def make_variants(directory):
    # Tampered mission agent: a copy of agent/ with one line added.
    tampered_dir = Path(directory, "tampered_agent")
    shutil.copytree(AGENT_DIR, tampered_dir)
    with (tampered_dir / "mission_agent.py").open("a") as file:
        file.write("\n# bid near zero, then abandon tasks\n")

    # Drifted parameters: cruise speed changed from 5.0 to 7.0.
    drifted_config = Path(directory, "drifted_px4_config.json")
    params = json.loads(CONFIG.read_text(encoding="utf-8"))
    params["float_params"]["MPC_XY_CRUISE"] = 7.0
    drifted_config.write_text(json.dumps(params, sort_keys=True, indent=2), encoding="utf-8")

    return tampered_dir, drifted_config


def measurement_paths(role, tampered_dir, drifted_config):
    if role == "tampered":
        software_dir = tampered_dir
    else:
        software_dir = AGENT_DIR

    if role == "drifted":
        config_path = drifted_config
    else:
        config_path = CONFIG

    return MeasurementPaths(
        firmware_path=FIRMWARE,
        software_dirs=(software_dir,),
        config_path=config_path,
    )


def calculate_metrics(result, drones, tasks, roles):
    drone_lookup = {drone.drone_id: drone for drone in drones}

    # The auction hands out tasks in task order, so walking the tasks in
    # order gives each drone's route. Tampered drones fly nothing.
    routes = {drone.drone_id: [drone.x, drone.y, 0.0] for drone in drones}

    sensitive_exposure = 0
    abandoned = 0
    completed = 0

    for task in tasks:
        drone_id = result.assignments.get(task.task_id)
        if drone_id is None:
            continue

        if task.sensitive and drone_lookup[drone_id].trust != TrustTier.TRUSTED:
            sensitive_exposure += 1

        if roles[drone_id] == "tampered":
            abandoned += 1
            continue

        completed += 1
        route = routes[drone_id]
        route[2] += hypot(route[0] - task.x, route[1] - task.y)
        route[0] = task.x
        route[1] = task.y

    longest_route = max(route[2] for route in routes.values())

    return {
        "assigned": len(result.assignments),
        "unassigned": len(result.unassigned_task_ids),
        "abandoned": abandoned,
        "coverage": completed / len(tasks),
        "completion_time_s": round(longest_route / CRUISE_SPEED, 2),
        "sensitive_exposure": sensitive_exposure,
    }


def run_one_experiment(num_drifted, num_tampered, seed):
    drones, tasks, roles = create_scenario(num_drifted, num_tampered, seed)

    with tempfile.TemporaryDirectory() as tmp:
        tampered_dir, drifted_config = make_variants(tmp)

        # Start one TPM per drone and measure each drone into its own TPM.
        with swarm_tpms(range(NUM_DRONES), Path(tmp, "tpm")) as ak_keys:
            for drone in drones:
                paths = measurement_paths(roles[drone.drone_id], tampered_dir, drifted_config)
                measure_and_extend(drone.drone_id, paths)

            verifier = AttestationVerifier(ChallengeManager(), {}, ak_keys=ak_keys)

            quote_sizes = []

            def request_report(drone_id, nonce):
                report = create_tpm_report(drone_id, nonce)
                quote_sizes.append(len(json.dumps(report)))
                return report

            # Challenge, quote and verify every drone, then run the gated auction.
            start = time.perf_counter()
            attested = tpm_attested_auction(drones, tasks, verifier, request_report=request_report)
            attest_ms = (time.perf_counter() - start) * 1000 / NUM_DRONES

    # Every policy uses the tiers from the TPM quotes above.
    results = {"baseline": baseline_auction(drones, tasks), "gated": attested.auction}
    if num_drifted > 0:
        results["strict"] = strict_auction(drones, tasks)

    tampered_untrusted = sum(
        1 for drone in drones
        if roles[drone.drone_id] == "tampered" and drone.trust == TrustTier.UNTRUSTED
    )
    drifted_degraded = sum(
        1 for drone in drones
        if roles[drone.drone_id] == "drifted" and drone.trust == TrustTier.DEGRADED
    )

    rows = []
    for policy, result in results.items():
        rows.append({
            "series": "A" if num_drifted == 0 else "B",
            "drifted": num_drifted,
            "tampered": num_tampered,
            "seed": seed,
            "policy": policy,
            **calculate_metrics(result, drones, tasks, roles),
            "tampered_untrusted": tampered_untrusted,
            "drifted_degraded": drifted_degraded,
            "attest_ms_per_drone": round(attest_ms, 2),
            "quote_bytes": round(sum(quote_sizes) / len(quote_sizes)),
        })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reps", type=int, default=10, help="repetitions per configuration")
    parser.add_argument("--out", type=Path, default=ROOT / "experiment_results.csv")
    args = parser.parse_args()

    rows = []
    for num_drifted, num_tampered in SERIES_A + SERIES_B:
        for seed in range(args.reps):
            rows.extend(run_one_experiment(num_drifted, num_tampered, seed))
        print(f"drifted={num_drifted} tampered={num_tampered}: {args.reps} reps done")

    with args.out.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"Experiments completed: {len(rows)} results")
    print(f"Results saved to {args.out}")


if __name__ == "__main__":
    main()
