from dataclasses import dataclass
from math import hypot
from collections.abc import Callable

from src.allocator.models import Drone, Task
from src.allocator.policy import eligible_drones, baseline_policy, strict_policy, gated_policy

# keep track of current pos and total route distance
@dataclass
class Route:
    x: float
    y: float
    length: float = 0.0

@dataclass
class AuctionResult:
    assignments: dict[int, int]
    unassigned_task_ids: list[int]
    total_cost: float

# helper function
# add task to drone route, update pos
def add_to_route(route: Route, task: Task) -> None:
    route.length += hypot(route.x - task.x, route.y - task.y)
    route.x = task.x
    route.y = task.y

# Allocate tasks to drones using a lowest-cost auction
def allocate_tasks(
    drones: list[Drone],
    tasks: list[Task],
    policy: Callable[[Drone, Task], bool],
    existing: dict[int, int] | None = None, # holds tasks that are already handed out; should be left out of fresh auction
) -> AuctionResult:
    """
    Notes:
        - Each task is assigned to at most one drone.
        - A drone may receive multiple tasks.
        - Tasks are processed in the order provided.
        - Equal-cost bids are resolved by choosing the lower drone ID.
        - tasks that already been assigned not reevaluated. stay put and count towards that drones route (existing dict)
    """

    # no dupes
    if len({drone.drone_id for drone in drones}) != len(drones):
        raise ValueError("Drone IDs must be unique.")

    if len({task.task_id for task in tasks}) != len(tasks):
        raise ValueError("Task IDs must be unique.")

    routes = {}
    for d in drones:
        routes[d.drone_id] = Route(d.x, d.y)

    tasks_by_id = {}
    for t in tasks:
        tasks_by_id[t.task_id] = t

    assignments: dict[int, int] = {}
    unassigned_task_ids: list[int] = []

    # keep existing assignments and include in each drones route
    for (task_id, drone_id) in (existing or {}).items():
        assignments[task_id] = drone_id
        add_to_route(routes[drone_id], tasks_by_id[task_id])

    # find drone to assign task to
    for task in tasks:
        if task.task_id in assignments:
            continue # task already assigned, skip
        bidders = eligible_drones(drones, task, policy)

        # No eligible drones = task unassigned
        if not bidders:
            unassigned_task_ids.append(task.task_id)
            continue

        def bid(drone):
            route = routes[drone.drone_id]
            return drone.bid_scale *  (route.length + hypot(route.x - task.x, route.y - task.y))

        # Select the drone with the lowest travel cost
        # Use drone ID to break ties deterministically
        winner = min(
            bidders,
            key=lambda drone: (
                bid(drone),
                drone.drone_id,
            ),
        )

        assignments[task.task_id] = winner.drone_id
        add_to_route(routes[winner.drone_id], task)

    total_cost = 0.0
    for route in routes.values():
        total_cost += route.length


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
        policy=baseline_policy,
    )

# Run the auction with attestation-based trust restrictions
def gated_auction(
    drones: list[Drone],
    tasks: list[Task],
) -> AuctionResult:
    return allocate_tasks(
        drones=drones,
        tasks=tasks,
        policy=gated_policy,
    )

# only fully trusted drones receive tasks
def strict_auction(drones: list[Drone], tasks: list[Task]) -> AuctionResult:
    return allocate_tasks(
        drones=drones,
        tasks=tasks,
        policy=strict_policy,
    )