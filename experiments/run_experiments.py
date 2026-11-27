import copy

from src.allocator.models import Drone, Task, TrustTier
from src.allocator.auction import baseline_auction, gated_auction
import csv
import random
from pathlib import Path


def create_scenario(num_drones, untrusted_fraction, seed):
    rng = random.Random(seed)

    drone_ids = list(range(num_drones))
    rng.shuffle(drone_ids)

    num_untrusted = round(
        num_drones * untrusted_fraction
    )

    untrusted_ids = set(drone_ids[:num_untrusted])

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
        else:
            drone.trust = TrustTier.TRUSTED

        drones.append(drone)

    tasks = [
        Task(task_id=0, x=5, y=0, sensitive=False),
        Task(task_id=1, x=10, y=0, sensitive=False),
        Task(task_id=2, x=15, y=0, sensitive=True),
        Task(task_id=3, x=20, y=0, sensitive=True),
        Task(task_id=4, x=25, y=0, sensitive=False),
        Task(task_id=5, x=30, y=0, sensitive=True),
        Task(task_id=6, x=35, y=0, sensitive=False),
        Task(task_id=7, x=40, y=0, sensitive=True),
    ]

    return drones, tasks


def calculate_metrics(result, drones, tasks):
    drone_lookup = {drone.drone_id: drone for drone in drones}
    task_lookup = {task.task_id: task for task in tasks}

    sensitive_violations = 0

    for task_id, drone_id in result.assignments.items():
        task = task_lookup[task_id]
        drone = drone_lookup[drone_id]

        if task.sensitive and drone.trust != TrustTier.TRUSTED:
            sensitive_violations += 1

    assigned_count = len(result.assignments)
    total_tasks = len(tasks)

    return {
        "assigned": assigned_count,
        "unassigned": len(result.unassigned_task_ids),
        "coverage": assigned_count / total_tasks,
        "cost": result.total_cost,
        "sensitive_violations": sensitive_violations,
    }


def run_one_experiment(num_drones, proportion, seed):
    drones, tasks = create_scenario(
        num_drones, proportion, seed
    )

    baseline_drones = copy.deepcopy(drones)
    baseline_tasks = copy.deepcopy(tasks)

    gated_drones = copy.deepcopy(drones)
    gated_tasks = copy.deepcopy(tasks)

    baseline_result = baseline_auction(
        baseline_drones, baseline_tasks
    )

    gated_result = gated_auction(
        gated_drones, gated_tasks
    )

    baseline_metrics = calculate_metrics(
        baseline_result, baseline_drones, baseline_tasks
    )

    gated_metrics = calculate_metrics(
        gated_result, gated_drones, gated_tasks
    )

    return baseline_metrics, gated_metrics


def main():
    num_drones = 10
    proportions = [0.0, 0.1, 0.2, 0.3, 0.5, 0.7]
    repetitions = 30

    rows = []

    for proportion in proportions:
        for seed in range(repetitions):

            baseline, gated = run_one_experiment(
                num_drones, proportion, seed
            )

            for auction_name, metrics in (
                ("baseline", baseline),
                ("gated", gated),
            ):
                rows.append({
                    "untrusted_fraction": proportion,
                    "seed": seed,
                    "auction": auction_name,
                    **metrics,
                })

    output_path = Path("experiment_results.csv")

    with output_path.open(
        "w", newline="", encoding="utf-8"
    ) as file:

        fieldnames = rows[0].keys()
        writer = csv.DictWriter(
            file, fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(rows)

    print(f"Experiments completed: {len(rows)} results")
    print(f"Results saved to {output_path}")


if __name__ == "__main__":
    main()