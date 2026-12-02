"""Allocator-only parameter sweeps (Emily).

Trust tiers are assigned directly (no TPM), so this isolates the auction into:
untrusted prevalence, swarm size, sensitive-task share and tier mix. 30 reps each. 
Writes allocator_sweep_results.csv. 
The TPM-attested experiment that matches the proposal is run_experiments.py.

Run in the container:  python experiments/run_allocator_sweeps.py
"""
import copy
import csv
import random
from pathlib import Path

from src.allocator.models import Drone, Task, TrustTier
from src.allocator.auction import baseline_auction, gated_auction

def create_scenario(
    num_drones,
    num_tasks,
    untrusted_fraction,
    degraded_fraction,
    sensitive_fraction,
    seed,
):
    """Build reproducible mixed trust swarm and task set"""

    # shuffled ids so trust levels vary across drone positions from run to run
    rng = random.Random(seed)

    drone_ids = list(range(num_drones))
    rng.shuffle(drone_ids)

    num_untrusted = round(num_drones * untrusted_fraction)
    num_degraded = round(num_drones * degraded_fraction)

    # prevent tier counts from exceeding swarm size
    num_untrusted = min(num_untrusted, num_drones)
    num_degraded = min(num_degraded, num_drones - num_untrusted)

    untrusted_ids = set(drone_ids[:num_untrusted])
    degraded_ids = set(
        drone_ids[num_untrusted:num_untrusted + num_degraded]
    )

    drones = []

    for drone_id in range(num_drones):
        drone = Drone(
            drone_id=drone_id,
            x=drone_id * 2,
            y=0,
            bid_scale=1.0,
        )

        if drone_id in untrusted_ids:
            drone.trust = TrustTier.UNTRUSTED
        elif drone_id in degraded_ids:
            drone.trust = TrustTier.DEGRADED
        else:
            drone.trust = TrustTier.TRUSTED

        drones.append(drone)

    tasks = []

    num_sensitive = round(num_tasks * sensitive_fraction)

    # choose sensitive tasks once for scenario
    # reuse choice for constructing tasks so task IDs and sensitivity stay consistent
    sensitive_ids = set(
        rng.sample(range(num_tasks), num_sensitive)
    )

    for task_id in range(num_tasks):
        tasks.append(
            Task(
                task_id=task_id,
                x=5 + task_id * 5,
                y=rng.randint(-5, 5),
                sensitive=task_id in sensitive_ids,
            )
        )

    return drones, tasks


def calculate_metrics(result, drones, tasks):
    """Summarize assignment coverage and security outcomes for one auction.

    A sensitive-task violation is counted when a task marked sensitive is assigned to any drone below the TRUSTED tier.
    """
    drone_lookup = {
        drone.drone_id: drone
        for drone in drones
    }

    task_lookup = {
        task.task_id: task
        for task in tasks
    }

    sensitive_violations = 0
    assigned_sensitive = 0
    assigned_ordinary = 0

    for task_id, drone_id in result.assignments.items():
        task = task_lookup[task_id]
        drone = drone_lookup[drone_id]

        if task.sensitive:
            assigned_sensitive += 1

            if drone.trust != TrustTier.TRUSTED:
                sensitive_violations += 1
        else:
            assigned_ordinary += 1

    total_sensitive = sum(
        task.sensitive for task in tasks
    )

    total_ordinary = len(tasks) - total_sensitive

    assigned_count = len(result.assignments)

    return {
        "assigned": assigned_count,
        "unassigned": len(result.unassigned_task_ids),
        "coverage": assigned_count / len(tasks) if tasks else 0,
        "cost": result.total_cost,
        "sensitive_violations": sensitive_violations,

        "assigned_sensitive": assigned_sensitive,
        "assigned_ordinary": assigned_ordinary,

        "sensitive_coverage": (
            assigned_sensitive / total_sensitive
            if total_sensitive else 1.0
        ),

        "ordinary_coverage": (
            assigned_ordinary / total_ordinary
            if total_ordinary else 1.0
        ),

        "sensitive_violation_rate": (
            sensitive_violations / assigned_sensitive
            if assigned_sensitive else 0.0
        ),
    }


def run_one_experiment(
    num_drones,
    num_tasks,
    untrusted_fraction,
    degraded_fraction,
    sensitive_fraction,
    seed,
):
    """Run the baseline and gated auctions against same scenarios"""
    drones, tasks = create_scenario(
        num_drones=num_drones,
        num_tasks=num_tasks,
        untrusted_fraction=untrusted_fraction,
        degraded_fraction=degraded_fraction,
        sensitive_fraction=sensitive_fraction,
        seed=seed,
    )

    baseline_drones = copy.deepcopy(drones)
    baseline_tasks = copy.deepcopy(tasks)

    gated_drones = copy.deepcopy(drones)
    gated_tasks = copy.deepcopy(tasks)

    # run both policies
    baseline_result = baseline_auction(
        baseline_drones,
        baseline_tasks,
    )

    gated_result = gated_auction(
        gated_drones,
        gated_tasks,
    )

    baseline_metrics = calculate_metrics(
        baseline_result,
        baseline_drones,
        baseline_tasks,
    )

    gated_metrics = calculate_metrics(
        gated_result,
        gated_drones,
        gated_tasks,
    )

    return baseline_metrics, gated_metrics

def get_experiment_configs():
    """Parameter settings for all sweep experiments."""
    configs = []

    # Experiment 1: Untrusted prevalence.
    for proportion in [0.0, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9]:
        configs.append({
            "experiment": "untrusted_prevalence",
            "num_drones": 10,
            "num_tasks": 8,
            "untrusted_fraction": proportion,
            "degraded_fraction": 0.0,
            "sensitive_fraction": 0.5,
        })

    # Experiment 2: Swarm scalability.
    for drone_count in [3, 5, 10, 15, 20, 30]:
        configs.append({
            "experiment": "swarm_scalability",
            "num_drones": drone_count,
            "num_tasks": 8,
            "untrusted_fraction": 0.3,
            "degraded_fraction": 0.0,
            "sensitive_fraction": 0.5,
        })

    # Experiment 3: Sensitive task prevalence.
    for proportion in [0.0, 0.25, 0.5, 0.75, 1.0]:
        configs.append({
            "experiment": "sensitive_task_prevalence",
            "num_drones": 10,
            "num_tasks": 8,
            "untrusted_fraction": 0.3,
            "degraded_fraction": 0.0,
            "sensitive_fraction": proportion,
        })

    # Experiment 4: Trust-tier distribution.
    for untrusted, degraded in [
        (0.0, 0.0),
        (0.1, 0.1),
        (0.2, 0.2),
        (0.3, 0.3),
        (0.5, 0.0),
        (0.0, 0.5),
        (0.7, 0.0),
        (0.0, 0.7),
    ]:
        configs.append({
            "experiment": "trust_tier_distribution",
            "num_drones": 10,
            "num_tasks": 8,
            "untrusted_fraction": untrusted,
            "degraded_fraction": degraded,
            "sensitive_fraction": 0.5,
        })

    return configs


def main():
    """Sweep each configuration repeatedly and save one CSV row per auction"""
    repetitions = 30
    rows = []

    configs = get_experiment_configs()

    for config in configs:

        for seed in range(repetitions):

            baseline, gated = run_one_experiment(
                num_drones=config["num_drones"],
                num_tasks=config["num_tasks"],
                untrusted_fraction=config["untrusted_fraction"],
                degraded_fraction=config["degraded_fraction"],
                sensitive_fraction=config["sensitive_fraction"],
                seed=seed,
            )

            for auction_name, metrics in (
                ("baseline", baseline),
                ("gated", gated),
            ):

                rows.append({
                    **config,
                    "seed": seed,
                    "auction": auction_name,
                    **metrics,
                })

    output_path = Path("allocator_sweep_results.csv")

    with output_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:

        fieldnames = rows[0].keys()

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
        )

        writer.writeheader()
        writer.writerows(rows)

    print(f"Experiments completed: {len(rows)} results")
    print(f"Configurations: {len(configs)}")
    print(f"Repetitions per configuration: {repetitions}")
    print(f"Results saved to: {output_path}")


if __name__ == "__main__":
    main()