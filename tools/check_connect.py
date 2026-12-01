"""Smoke test: connect to N simulated drones and wait until each is ready to fly.

Drone i listens on udpin://0.0.0.0:(14540+i) and gets its own mavsdk_server on
gRPC port 50051+i.
"""
import argparse
import asyncio

from mavsdk import System


async def connect_drone(i: int) -> System:
    drone = System(port=50051 + i)
    await drone.connect(system_address=f"udpin://0.0.0.0:{14540 + i}")
    async for state in drone.core.connection_state():
        if state.is_connected:
            print(f"drone {i}: connected on port {14540 + i}")
            break
    async for health in drone.telemetry.health():
        if health.is_global_position_ok and health.is_home_position_ok:
            print(f"drone {i}: global position and home OK")
            break
    async for pv in drone.telemetry.position_velocity_ned():
        print(f"drone {i}: local position = {pv.position}")
        break
    return drone


async def main(n: int, fly: bool) -> None:
    drones = await asyncio.wait_for(
        asyncio.gather(*(connect_drone(i) for i in range(n))), timeout=120
    )
    if fly:
        await asyncio.gather(*(d.action.arm() for d in drones))
        await asyncio.gather(*(d.action.takeoff() for d in drones))
        print("takeoff commanded; waiting 15 s")
        await asyncio.sleep(15)
        for i, d in enumerate(drones):
            async for pos in d.telemetry.position():
                print(f"drone {i}: relative altitude {pos.relative_altitude_m:.1f} m")
                break
        await asyncio.gather(*(d.action.land() for d in drones))
    print(f"OK: {n} drone(s) ready")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=1, help="number of drones")
    parser.add_argument("--fly", action="store_true", help="also arm, take off and land")
    args = parser.parse_args()
    asyncio.run(main(args.n, args.fly))
