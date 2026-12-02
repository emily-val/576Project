import asyncio
import json
from pathlib import Path

from mavsdk import System


async def main():
    drone = System()
    await drone.connect(system_address="udp://:14540")

    print("Waiting for PX4 connection...")

    async for state in drone.core.connection_state():
        if state.is_connected:
            break

    print("Connected. Retrieving parameters...")

    params = await drone.param.get_all_params()

    config = {
        "int_params": {
            p.name: p.value for p in params.int_params
        },
        "float_params": {
            p.name: p.value for p in params.float_params
        },
    }

    output = Path("measure_targets")
    output.mkdir(exist_ok=True)

    destination = output / "px4_config.json"

    destination.write_text(
        json.dumps(config, sort_keys=True, indent=2),
        encoding="utf-8",
    )

    print(f"Captured {len(config['int_params'])} integer parameters")
    print(f"Captured {len(config['float_params'])} float parameters")
    print(f"Saved to {destination}")


if __name__ == "__main__":
    asyncio.run(main())