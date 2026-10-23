from dataclasses import dataclass
from math import hypot

from src.allocator.models import Drone, Task
from src.allocator.policy import can_receive_task

@dataclass
class AuctionResult:
    assignments: dict[int, int]
    unassigned_task_ids: list[int]
    total_cost: float


def calculate_cost(drone: Drone, task: Task) -> float:
    # Calculate the drone's travel cost to a task using Euclidean distance
    # Lower costs indicate that a drone is closer to the task
    return hypot(
        drone.x - task.x,
        drone.y - task.y,
    )

# Allocate tasks to drones using a lowest-cost auction
def allocate_tasks(
    drones: list[Drone],
    tasks: list[Task],
    enforce_trust: bool = False,
) -> AuctionResult:
    """
    Notes:
        - Each task is assigned to at most one drone.
        - A drone may receive multiple tasks.
        - Tasks are processed in the order provided.
        - Equal-cost bids are resolved by choosing the lower drone ID.
        - This is a simple greedy auction, not a globally optimal
          multi-task assignment algorithm. (Placeholder)
    """
    if len({drone.drone_id for drone in drones}) != len(drones):
        raise ValueError("Drone IDs must be unique.")

    if len({task.task_id for task in tasks}) != len(tasks):
        raise ValueError("Task IDs must be unique.")

    assignments: dict[int, int] = {}
    unassigned_task_ids: list[int] = []
    total_cost = 0.0

    for task in tasks:
        if enforce_trust:
            bidders = [
                drone
                for drone in drones
                if can_receive_task(drone, task)
            ]
        else:
            bidders = list(drones)
        # No eligible drones means the task remains unassigned
        if not bidders:
            unassigned_task_ids.append(task.task_id)
            continue

        # Select the drone with the lowest travel cost
        # Use drone ID to break ties deterministically
        winner = min(
            bidders,
            key=lambda drone: (
                calculate_cost(drone, task),
                drone.drone_id,
            ),
        )

        assignments[task.task_id] = winner.drone_id
        total_cost += calculate_cost(winner, task)

    return AuctionResult(
        assignments=assignments,
        unassigned_task_ids=unassigned_task_ids,
        total_cost=total_cost,
    )

# Baseline auction without trust restrictions
def baseline_auction(
    drones: list[Drone],
    tasks: list[Task],
) -> AuctionResult:
    return allocate_tasks(
        drones=drones,
        tasks=tasks,
        enforce_trust=False,
    )

# Run the auction with attestation-based trust restrictions
def gated_auction(
    drones: list[Drone],
    tasks: list[Task],
) -> AuctionResult:
    return allocate_tasks(
        drones=drones,
        tasks=tasks,
        enforce_trust=True,
    )