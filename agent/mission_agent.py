"""Mission agent: fly the survey cells this drone won in the auction.

Every .py file in agent/ is measured into PCR 8 at launch, so any edit
(including flipping ABANDON_TASKS) makes the drone untrusted until
tools/generate_baseline.py is re-run.
"""
import asyncio
import math
import time

from mavsdk import System

# The tampered agent variant sets this to True: the drone still takes off,
# but abandons every task it won.
ABANDON_TASKS = False

EARTH_RADIUS_M = 6371000.0
REACHED_M = 1.5            # a cell counts as visited within this distance
WAYPOINT_TIMEOUT_S = 60


def offset_to_latlon(origin_lat, origin_lon, east_m, north_m):
    # Small-area conversion from metres east/north of the origin to lat/lon.
    lat = origin_lat + math.degrees(north_m / EARTH_RADIUS_M)
    lon = origin_lon + math.degrees(
        east_m / (EARTH_RADIUS_M * math.cos(math.radians(origin_lat)))
    )
    return lat, lon


def distance_m(lat1, lon1, lat2, lon2):
    north = math.radians(lat2 - lat1) * EARTH_RADIUS_M
    east = math.radians(lon2 - lon1) * EARTH_RADIUS_M * math.cos(math.radians(lat1))
    return math.hypot(north, east)


async def first(stream):
    async for item in stream:
        return item


async def connect(i: int) -> System:
    # Drone i: MAVLink on udp 14540+i, its own mavsdk_server on 50051+i.
    drone = System(port=50051 + i)
    await drone.connect(system_address=f"udpin://0.0.0.0:{14540 + i}")
    async for state in drone.core.connection_state():
        if state.is_connected:
            break
    async for health in drone.telemetry.health():
        if health.is_global_position_ok and health.is_home_position_ok:
            break
    return drone


async def wait_until_reached(drone, lat, lon, timeout=WAYPOINT_TIMEOUT_S):
    deadline = time.monotonic() + timeout
    async for position in drone.telemetry.position():
        if distance_m(position.latitude_deg, position.longitude_deg, lat, lon) < REACHED_M:
            return True
        if time.monotonic() > deadline:
            return False


async def wait_until_altitude(drone, altitude_m, timeout=30):
    deadline = time.monotonic() + timeout
    async for position in drone.telemetry.position():
        if position.relative_altitude_m >= altitude_m - 0.5:
            return True
        if time.monotonic() > deadline:
            return False


async def wait_until_landed_and_disarmed(drone, timeout=90):
    deadline = time.monotonic() + timeout
    async for in_air in drone.telemetry.in_air():
        if not in_air or time.monotonic() > deadline:
            break
    async for armed in drone.telemetry.armed():
        if not armed or time.monotonic() > deadline:
            break


async def fly_mission(drone, cells, altitude_m, abandon=ABANDON_TASKS):
    """Take off, visit each (lat, lon) cell in order, return home and land.

    Returns, for each cell, the seconds from the first waypoint command until
    the drone reached it, or None if it never did.
    """
    home = await first(drone.telemetry.home())
    async for health in drone.telemetry.health():
        if health.is_armable:
            break

    await drone.action.set_takeoff_altitude(altitude_m)
    await drone.action.arm()
    await drone.action.takeoff()
    await wait_until_altitude(drone, altitude_m)

    target_alt = home.absolute_altitude_m + altitude_m
    reached = [None] * len(cells)

    if abandon:
        await asyncio.sleep(3)  # hover, visit nothing
    else:
        start = time.monotonic()
        for index, (lat, lon) in enumerate(cells):
            await drone.action.goto_location(lat, lon, target_alt, 0)
            if await wait_until_reached(drone, lat, lon):
                reached[index] = time.monotonic() - start

    # Return to launch: fly back over home at the same altitude, then land.
    await drone.action.goto_location(home.latitude_deg, home.longitude_deg, target_alt, 0)
    await wait_until_reached(drone, home.latitude_deg, home.longitude_deg)
    await drone.action.land()
    await wait_until_landed_and_disarmed(drone)

    return reached
