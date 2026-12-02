"""Tests the baseline and gated allocation policies by flying drones in PX4 SITL and Gazebo.

At the start of each run, we set up a separate software TPM for each drone. 
Tampered drones run a modified version of the mission agent with ABANDON_TASKS = True. 
Then, measure and attest each drone to determine its trust tier before running both allocation policies.
Once tasks are assigned, all drones fly their assigned routes simultaneously for each policy.

Start the drones first:   NUM_DRONES=4 docker compose -f docker/compose.yml up -d sim
Then run:                 docker compose -f docker/compose.yml run --rm --no-deps dev \
                              python experiments/run_flights.py
"""
import argparse
import asyncio
import csv
import importlib.util
import random
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

from experiments.run_experiments import (
    AGENT_DIR,
    CONFIG,
    FIRMWARE,
    TAMPERED_BID_SCALE,
    calculate_metrics,
    create_tasks,
    make_variants,
)
from src.allocator.auction import baseline_auction
from src.allocator.coordinator import tpm_attested_auction
from src.allocator.models import Drone
from src.attestation.measurements import MeasurementPaths, measure_and_extend
from src.attestation.swtpm import swarm_tpms
from src.attestation.verifier import AttestationVerifier, ChallengeManager


ROOT = Path(__file__).resolve().parents[1]
FLIGHT_TIMEOUT_S = 600


def load_agent(path, name):
    # Import a mission agent from a file, so a tampered drone really runs
    # the tampered copy that was measured into its TPM.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_tampered_agent(directory):
    tampered_dir = Path(directory, "tampered_agent")
    shutil.copytree(AGENT_DIR, tampered_dir)
    agent_file = tampered_dir / "mission_agent.py"
    source = agent_file.read_text(encoding="utf-8")
    agent_file.write_text(
        source.replace("ABANDON_TASKS = False", "ABANDON_TASKS = True", 1),
        encoding="utf-8",
    )
    return tampered_dir


def create_scenario(num_drones, num_tampered, seed, num_drifted=0):
    rng = random.Random(seed)
    drone_ids = list(range(num_drones))
    rng.shuffle(drone_ids)

    roles = {i: "good" for i in range(num_drones)}
    for i in drone_ids[:num_tampered]:
        roles[i] = "tampered"
    for i in drone_ids[num_tampered:num_tampered + num_drifted]:
        roles[i] = "drifted"

    # Same spawn positions as sim/launch_px4.sh: drone i at (2i, 0) metres.
    drones = [
        Drone(drone_id=i, x=2 * i, y=0,
              bid_scale=TAMPERED_BID_SCALE if roles[i] == "tampered" else 1.0)
        for i in range(num_drones)
    ]
    return drones, create_tasks(), roles


def drifted_config(directory):
    # The same drifted px4_config.json as run_experiments.py (cruise 5 -> 7).
    _, config = make_variants(Path(directory, "variants"))
    return config


def attest(drones, tasks, roles, tampered_dir, tmp):
    # Real per-drone TPM attestation, then the gated auction.
    drifted = drifted_config(tmp)
    with swarm_tpms([d.drone_id for d in drones], Path(tmp, "tpm")) as ak_keys:
        for drone in drones:
            role = roles[drone.drone_id]
            software_dir = tampered_dir if role == "tampered" else AGENT_DIR
            config = drifted if role == "drifted" else CONFIG
            measure_and_extend(drone.drone_id, MeasurementPaths(FIRMWARE, (software_dir,), config))
        verifier = AttestationVerifier(ChallengeManager(), {}, ak_keys=ak_keys)
        return tpm_attested_auction(drones, tasks, verifier)


async def fly_policy(systems, agents, origin, result, drones, tasks, roles):
    good_agent = agents["good"]

    # Each drone's cells, in the order the auction assigned them.
    cells_by_drone = defaultdict(list)
    for task in tasks:
        drone_id = result.assignments.get(task.task_id)
        if drone_id is not None:
            cells_by_drone[drone_id].append(task)

    flights = []
    for drone_id, its_tasks in cells_by_drone.items():
        cells = [good_agent.offset_to_latlon(*origin, task.x, task.y) for task in its_tasks]
        agent = agents["tampered" if roles[drone_id] == "tampered" else "good"]
        # Separate altitudes so drones never meet.
        flights.append(agent.fly_mission(systems[drone_id], cells, altitude_m=5 + 3 * drone_id))

    reached = await asyncio.wait_for(asyncio.gather(*flights), FLIGHT_TIMEOUT_S)
    times = [t for drone_times in reached for t in drone_times if t is not None]

    estimate = calculate_metrics(result, drones, tasks, roles)
    return {
        "visited": len(times),
        "coverage": len(times) / len(tasks),
        "completion_time_s": round(max(times), 2) if times else "",
        "est_completion_time_s": estimate["completion_time_s"] if times else "",
        "abandoned": estimate["abandoned"],
        "sensitive_exposure": estimate["sensitive_exposure"],
    }


async def main(args):
    with tempfile.TemporaryDirectory() as tmp:
        tampered_dir = make_tampered_agent(tmp)
        agents = {
            "good": load_agent(AGENT_DIR / "mission_agent.py", "agent_good"),
            "tampered": load_agent(tampered_dir / "mission_agent.py", "agent_tampered"),
        }

        print(f"connecting to {args.n} drones...")
        systems = await asyncio.wait_for(
            asyncio.gather(*(agents["good"].connect(i) for i in range(args.n))), 120
        )
        # Drone 0 spawns at the world origin, so its home is (0, 0).
        home = await agents["good"].first(systems[0].telemetry.home())
        origin = (home.latitude_deg, home.longitude_deg)

        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", newline="", encoding="utf-8") as file:
            writer = None
            for num_tampered in args.tampered:
                for seed in range(args.reps):
                    drones, tasks, roles = create_scenario(args.n, num_tampered, seed)
                    with tempfile.TemporaryDirectory() as run_tmp:
                        attested = attest(drones, tasks, roles, tampered_dir, run_tmp)

                    results = {
                        "baseline": baseline_auction(drones, tasks),
                        "gated": attested.auction,
                    }
                    for policy, result in results.items():
                        print(f"tampered={num_tampered} seed={seed} {policy}: flying...", flush=True)
                        metrics = await fly_policy(systems, agents, origin, result, drones, tasks, roles)
                        row = {
                            "drones": args.n,
                            "tampered": num_tampered,
                            "seed": seed,
                            "policy": policy,
                            "tiers": " ".join(d.trust.value for d in drones),
                            **metrics,
                        }
                        print(f"  {row}", flush=True)
                        if writer is None:
                            writer = csv.DictWriter(file, fieldnames=row.keys())
                            writer.writeheader()
                        writer.writerow(row)
                        file.flush()  # keep finished flights if a later one fails

    print(f"Results saved to {args.out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=4, help="number of drones (must match NUM_DRONES)")
    parser.add_argument("--tampered", type=int, nargs="+", default=[0, 1, 2])
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--out", type=Path, default=ROOT / "flight_results.csv")
    asyncio.run(main(parser.parse_args()))
