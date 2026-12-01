"""Record baseline, strict and gated flights with position logs.

Same setup as run_flights.py (real TPM attestation, tampered drones run the
tampered agent), with 1 tampered and 1 drifted drone by default so all three
tiers appear. Every drone's position is sampled during the flight and saved
to JSON for tools/render_replay.py.

Start the drones first:   NUM_DRONES=4 docker compose -f docker/compose.yml up -d sim
Then run:                 docker compose -f docker/compose.yml run --rm --no-deps dev \
                              python tools/record_replay.py
"""
import argparse
import asyncio
import json
import math
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from experiments.run_experiments import AGENT_DIR
from experiments.run_flights import attest, create_scenario, load_agent, make_tampered_agent
from src.allocator.auction import baseline_auction, strict_auction


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_S = 0.2   # 5 position samples per second per drone


def to_local(origin, lat, lon, radius):
    # Inverse of offset_to_latlon: metres east/north of the origin.
    north = math.radians(lat - origin[0]) * radius
    east = math.radians(lon - origin[1]) * radius * math.cos(math.radians(origin[0]))
    return east, north


async def log_positions(drone, origin, radius, start, track):
    next_sample = 0.0
    async for position in drone.telemetry.position():
        now = time.monotonic() - start
        if now >= next_sample:
            east, north = to_local(origin, position.latitude_deg, position.longitude_deg, radius)
            track.append([round(now, 2), round(east, 2), round(north, 2),
                          round(position.relative_altitude_m, 2)])
            next_sample = now + SAMPLE_S


async def record_flight(systems, agents, origin, result, tasks, roles):
    good_agent = agents["good"]
    cells_by_drone = defaultdict(list)
    for task in tasks:
        drone_id = result.assignments.get(task.task_id)
        if drone_id is not None:
            cells_by_drone[drone_id].append(task)

    start = time.monotonic()
    tracks = {drone_id: [] for drone_id in systems}
    loggers = [
        asyncio.create_task(log_positions(
            systems[drone_id], origin, good_agent.EARTH_RADIUS_M, start, tracks[drone_id]))
        for drone_id in systems
    ]

    flights = []
    for drone_id, its_tasks in cells_by_drone.items():
        cells = [good_agent.offset_to_latlon(*origin, task.x, task.y) for task in its_tasks]
        agent = agents["tampered" if roles[drone_id] == "tampered" else "good"]
        flights.append(agent.fly_mission(
            systems[drone_id], cells, altitude_m=5 + 3 * drone_id))
    await asyncio.wait_for(asyncio.gather(*flights), 600)
    await asyncio.sleep(1)   # one more second of everyone on the ground

    for logger in loggers:
        logger.cancel()
    return {str(drone_id): track for drone_id, track in tracks.items()}


async def main(args):
    with tempfile.TemporaryDirectory() as tmp:
        tampered_dir = make_tampered_agent(tmp)
        agents = {
            "good": load_agent(AGENT_DIR / "mission_agent.py", "agent_good"),
            "tampered": load_agent(tampered_dir / "mission_agent.py", "agent_tampered"),
        }

        systems_list = await asyncio.wait_for(
            asyncio.gather(*(agents["good"].connect(i) for i in range(args.n))), 120
        )
        systems = dict(enumerate(systems_list))
        home = await agents["good"].first(systems[0].telemetry.home())
        origin = (home.latitude_deg, home.longitude_deg)

        drones, tasks, roles = create_scenario(args.n, args.tampered, args.seed, args.drifted)
        with tempfile.TemporaryDirectory() as run_tmp:
            attested = attest(drones, tasks, roles, tampered_dir, run_tmp)

        results = {"baseline": baseline_auction(drones, tasks)}
        if args.drifted:
            results["strict"] = strict_auction(drones, tasks)
        results["gated"] = attested.auction
        replay = {
            "drones": {
                str(d.drone_id): {"x": d.x, "y": d.y, "role": roles[d.drone_id], "tier": d.trust.value}
                for d in drones
            },
            "tasks": [{"id": t.task_id, "x": t.x, "y": t.y, "sensitive": t.sensitive} for t in tasks],
            "flights": {},
        }
        for policy, result in results.items():
            print(f"recording {policy} flight...", flush=True)
            replay["flights"][policy] = {
                "assignments": {str(k): v for k, v in result.assignments.items()},
                "tracks": await record_flight(systems, agents, origin, result, tasks, roles),
            }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(replay), encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=4)
    parser.add_argument("--tampered", type=int, default=1)
    parser.add_argument("--drifted", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=ROOT / "plots" / "replay_tiers.json")
    asyncio.run(main(parser.parse_args()))
