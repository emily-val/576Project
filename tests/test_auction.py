from src.allocator.models import Drone, Task, TrustTier
from src.allocator.auction import baseline_auction, gated_auction

drones = [
    Drone(0, 0.0, 0.0, TrustTier.TRUSTED),
    Drone(1, 2.0, 0.0, TrustTier.DEGRADED),
    Drone(2, 5.0, 0.0, TrustTier.UNTRUSTED),
]

tasks = [
    Task(0, 1.0, 0.0, sensitive=False),
    Task(1, 4.0, 0.0, sensitive=True),
]

baseline = baseline_auction(drones, tasks)
gated = gated_auction(drones, tasks)

print("Baseline assignments:", baseline.assignments)
print("Baseline unassigned:", baseline.unassigned_task_ids)
print("Baseline total cost:", baseline.total_cost)

print("Gated assignments:", gated.assignments)
print("Gated unassigned:", gated.unassigned_task_ids)
print("Gated total cost:", gated.total_cost)