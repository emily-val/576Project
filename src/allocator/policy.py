from src.allocator.models import Drone, Task, TrustTier


def can_receive_task(drone: Drone, task: Task) -> bool:
    if drone.trust == TrustTier.UNTRUSTED:
        return False

    if task.sensitive and drone.trust != TrustTier.TRUSTED:
        return False

    return True


def eligible_drones(
    drones: list[Drone],
    task: Task,
) -> list[Drone]:
    # return all eligible drones for specified task 

    return [
        drone
        for drone in drones
        if can_receive_task(drone, task)
    ]