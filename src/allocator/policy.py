from src.allocator.models import Drone, Task, TrustTier


def can_receive_task(drone: Drone, task: Task) -> bool:
    if drone.trust == TrustTier.UNTRUSTED:
        return False

    if task.sensitive and drone.trust != TrustTier.TRUSTED:
        return False

    return True

def baseline_policy(drone: Drone, task: Task) -> bool:
    return True
    # the case where these is NO trust checks

def strict_policy(drone: Drone, task: Task) -> bool:
    return drone.trust == TrustTier.TRUSTED
    # the case where only 100% trusted dones can work

gated_policy = can_receive_task # <-- our tiered design


def eligible_drones(
    drones: list[Drone],
    task: Task,
    policy = can_receive_task,
) -> list[Drone]:
    # return all eligible drones for specified task 

    return [
        drone
        for drone in drones
        if policy(drone, task)
    ]