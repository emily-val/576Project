# Attestation-Gated Task Allocation for a UAV Swarm

CS 476 term project (Binghamton, Fall 2026). A simulated swarm of PX4 drones in
which remote attestation gives each drone a trust
tier, and a tier-aware auction keeps sensitive tasks away from drones that
aren't fully trusted.

## Problem

Swarm task-allocation auctions assume every drone runs correct software. A
tampered drone can bid near-zero costs, win most of the tasks, then abandon
them. Removing every suspect drone protects the mission but slows it down,
because honest drones whose parameters merely drifted get thrown out too.

## Solution

Each drone has its own software TPM (swtpm) with its own attestation key (AK).
At launch the drone measures itself into three PCRs:

| PCR | Measures |
| --- | --- |
| 8 | Mission-agent code (`agent/`) |
| 9 | Flight parameters (`measure_targets/px4_config.json`) |
| 10 | PX4 firmware binary |

Before each auction the ground station (the RFC 9334 Verifier and Relying
Party) sends each drone a fresh nonce. The drone answers with a TPM quote: its
PCR values and the nonce, signed by its AK. The ground station checks the
signature against that drone's enrolled public key, checks the nonce, and
compares the PCRs with the known-good values in `trusted_baseline.json`:

| Tier | Result | Allowed tasks |
| --- | --- | --- |
| Trusted | Valid quote, all PCRs match | Sensitive and general |
| Degraded | Valid quote, code and firmware match, parameters differ | General only |
| Untrusted | Bad signature or nonce, code or firmware differ, or no answer | None |

Because PCRs can only be extended, never set, a tampered drone can't report the
known-good values after measuring itself.


## Setup

Everything runs inside one Docker image (PX4 SITL + Gazebo Harmonic, swtpm,
tpm2-tools, Python 3.12), so the steps are the same on macOS (Apple silicon)
and x86 Linux.

1. Install Docker (Docker Desktop on macOS). 4 GB of memory for the Docker VM
   is enough for 4 drones.
2. Build the image from the repo root:
   ```sh
   docker compose -f docker/compose.yml build
   ```
3. Start N headless drones (instance i uses MAVLink port 14540+i):
   ```sh
   NUM_DRONES=2 docker compose -f docker/compose.yml up -d sim
   ```
   If you are using Windows, run this instead:
    ```sh
   $env:NUM_DRONES = "2"
   docker compose -f docker/compose.yml up -d sim
   ```
   PX4 logs are written to `logs/px4_<i>.log`.
4. Run the smoke test (connect, take off to 2.5 m, land):
   ```sh
   docker compose -f docker/compose.yml run --rm --no-deps dev python tools/check_connect.py -n 2 --fly
   ```
   For Windows, run this command first, in your project root:
   ```sh
   $content = [System.IO.File]::ReadAllText("$PWD\sim\launch_px4.sh")
   $content = $content -replace "`r`n", "`n"
   [System.IO.File]::WriteAllText(
       "$PWD\sim\launch_px4.sh",
       $content,
       [System.Text.UTF8Encoding]::new($false)
   )
   ```
   Always pass `--no-deps`. Without it Compose may recreate `sim` and kill the drones.
5. Stop the simulation:
   ```sh
   docker compose -f docker/compose.yml down
   ```


## Running

All commands run inside the container from the repo root.

Tests (start their own swtpm instances; no drones needed):
```sh
docker run --rm -v "$PWD":/workspace -w /workspace -e PYTHONPATH=/workspace uav-swarm:dev pytest -q
```

TPM-attested allocation demo: 4 drones, drone 2 drifted, drone 3 tampered and
drifted. It prints each verified trust tier and the resulting gated task
assignments:
```sh
docker run --rm -v "$PWD":/workspace -w /workspace -e PYTHONPATH=/workspace uav-swarm:dev \
  python tools/verify_tpm_quote.py -n 4 --tampered 3 --drifted 2 3
```

Allocation experiment: 8 drones, 20 survey cells (5 sensitive), real TPM
attestation in every run. Series A is 0/2/4/6/8 tampered drones; Series B is
1+1 to 4+4 drifted+tampered drones; 10 reps each. Writes to `experiment_results.csv`. Nothing is actually flown
```sh
docker run --rm -v "$PWD":/workspace -w /workspace -e PYTHONPATH=/workspace uav-swarm:dev \
  python experiments/run_experiments.py
```

Flight experiment: real PX4 SITL + Gazebo flights with 4 drones, 0/1/2
tampered, baseline vs. gated, 3 reps (18 flights, about 20 minutes). Tampered
drones run a modified copy of `agent/mission_agent.py` that abandons its
tasks. Writes `flight_results.csv`.
```sh
NUM_DRONES=4 docker compose -f docker/compose.yml up -d sim
docker compose -f docker/compose.yml run --rm --no-deps dev python experiments/run_flights.py
```

Plots (writes `plots/*.png` and prints a summary table):
```sh
docker run --rm -v "$PWD":/workspace -w /workspace -e PYTHONPATH=/workspace uav-swarm:dev \
  python tools/plot_results.py
```

Flight replay GIF (`plots/replay_tiers.gif`): 4 drones, one drifted, one
tampered, flown under baseline, strict and gated, drawn side by side from
logged telemetry. Needs the 4 drones running:
```sh
docker compose -f docker/compose.yml run --rm --no-deps dev python tools/record_replay.py
docker run --rm -v "$PWD":/workspace -w /workspace -e PYTHONPATH=/workspace uav-swarm:dev \
  python tools/render_replay.py
```

After changing anything in `agent/`, the PX4 config or the firmware, regenerate
the known-good values (also needed on a new machine, since the PX4 binary
differs between x86 and ARM):
```sh
docker run --rm -v "$PWD":/workspace -w /workspace -e PYTHONPATH=/workspace uav-swarm:dev \
  python tools/generate_baseline.py
```

