from src.allocator.models import Drone, Task, TrustTier
from src.allocator.auction import allocate_tasks, baseline_auction, gated_auction, strict_auction
from src.allocator.policy import gated_policy
import pytest

# drones = [
#     Drone(0, 0.0, 0.0, TrustTier.TRUSTED),
#     Drone(1, 2.0, 0.0, TrustTier.DEGRADED),
#     Drone(2, 5.0, 0.0, TrustTier.UNTRUSTED),
# ]

# tasks = [
#     Task(0, 1.0, 0.0, sensitive=False),
#     Task(1, 4.0, 0.0, sensitive=True),
# ]

# baseline = baseline_auction(drones, tasks)
# gated = gated_auction(drones, tasks)

# print("Baseline assignments:", baseline.assignments)
# print("Baseline unassigned:", baseline.unassigned_task_ids)
# print("Baseline total cost:", baseline.total_cost)

# print("Gated assignments:", gated.assignments)
# print("Gated unassigned:", gated.unassigned_task_ids)
# print("Gated total cost:", gated.total_cost)

def three_drone_example():
    # og scenario; one drone of each tier
    drones = [
        Drone(0, 0.0, 0.0, TrustTier.TRUSTED),
        Drone(1, 2.0, 0.0, TrustTier.DEGRADED),
        Drone(2, 5.0, 0.0, TrustTier.UNTRUSTED),
    ]
    tasks = [
        Task(0, 1.0, 0.0, sensitive=False),
        Task(1, 4.0, 0.0, sensitive=True),
    ]

    return drones, tasks

def test1():
    # sensitive task on trusted drone
    drones, tasks = three_drone_example()
    result = gated_auction(drones, tasks)
    assert result.assignments == {0: 0, 1: 0}
    assert result.total_cost == pytest.approx(4.0)

def test2():
    # lying drone
     drones = [
        Drone(0, 0.0, 0.0, TrustTier.TRUSTED),
        Drone(1, 10.0, 0.0, TrustTier.UNTRUSTED, bid_scale=0.01),
     ]
     tasks = [Task(0, 1.0, 0.0), Task(1, 2.0, 0.0), Task(2, 3.0, 0.0)]
     result = baseline_auction(drones, tasks)
     assert result.assignments == {0: 1, 1: 1, 2: 1}

def test3():
    # crash on purpose; duplicate IDs fail
    drones = [Drone(0, 0.0, 0.0), Drone(0, 1.0, 1.0)]
    with pytest.raises(ValueError):
        gated_auction(drones, [Task(0, 1.0, 0.0)])

def test4():
    # let untrusted win
    drones, tasks = three_drone_example()
    result = baseline_auction(drones, tasks)
    assert result.assignments == {0: 0, 1: 2}

def test5():
    # strict auction; exlude degraded drones
    drones, tasks = three_drone_example()
    result = strict_auction(drones, tasks)
    assert result.assignments == {0: 0, 1: 0}

def test6():
    # sensitive tasks without a fully trusted drone
    drone = [Drone(0, 0.0, 0.0, TrustTier.DEGRADED)]
    task = [Task(0, 1.0, 0.0, sensitive=True)]
    result = gated_auction(drone, task)
    assert(result.unassigned_task_ids == [0])

def test7():
    # total cost follows route
    drone = [Drone(0, 0.0, 0.0, TrustTier.TRUSTED)]
    task = [Task(0, 10.0, 0.0), Task(1, 11.0, 0.0)]
    assert(allocate_tasks(drone, task, gated_policy).total_cost == pytest.approx(11.0))

def test8():
    # make sure work is being shared
    drones = [Drone(0, 0.0, 0.0, TrustTier.TRUSTED), Drone(1, 0.0, 0.0, TrustTier.TRUSTED)]
    tasks = [Task(0, 10.0, 0.0), Task(1, -10.0, 0.0)]
    result = gated_auction(drones, tasks)
    assert result.assignments == {0: 0, 1: 1}

def test9():
    # liar is blocked
    drones = [
            Drone(0, 0.0, 0.0, TrustTier.TRUSTED),
            Drone(1, 10.0, 0.0, TrustTier.UNTRUSTED, bid_scale=0.01),
    ]
    tasks = [Task(0, 1.0, 0.0), Task(1, 2.0, 0.0), Task(2, 3.0, 0.0)]
    result = gated_auction(drones, tasks)
    assert result.assignments == {0: 0, 1: 0, 2: 0}

def test10():
    # existing tasks not reevaluated
    drones = [
        Drone(0, 0.0, 0.0, TrustTier.TRUSTED),
        Drone(1, 10.0, 0.0, TrustTier.TRUSTED),
    ]
    tasks = [
        Task(0, 1.0, 0.0), 
        Task(1, 9.0, 0.0), 
    ]
    result = allocate_tasks(drones, tasks, gated_policy, existing={1: 0})
    assert result.assignments == {1: 0, 0: 1}