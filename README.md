# Attestation-Gated Task Allocation for a UAV Swarm

CS 476 term project (Binghamton, Fall 2026). A simulated swarm of PX4 drones in
which an attestation-inspired workflow gives each drone a trust tier (trusted,
degraded, untrusted), and a tier-aware auction keeps sensitive tasks away from
drones that aren't fully trusted.

The current Python prototype authenticates simulated reports with HMAC-SHA256
and demo shared secrets. It does not create TPM quotes, use TPM-protected keys,
or provide asymmetric digital signatures. Measurements are also simulated.
Attestation challenges are tracked in memory by the verifier process and are
one-time-use and expiring; persistent or multi-instance deployments need
shared durable challenge storage.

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
5. Run the smoke test (connect, take off to 2.5 m, land):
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
7. Stop the simulation:
   ```sh
   docker compose -f docker/compose.yml down
   ```

Notes:
- `mavsdk` is pinned to 3.17.4. Version 4 replaced the asyncio `System()` API.
  The FutureWarning it prints about the `mavsdk-grpc` rename is expected.
- The PX4 base image is pinned by digest in `docker/Dockerfile`.
- `PX4_SIM_SPEED_FACTOR` stays at 1 because attestation timing is wall-clock.

## Design decisions

- Attestation is checked centrally by the ground station (the RFC 9334 Verifier
  and Relying Party). Short-lived signed tier tokens are planned after check-in;
  the current report authentication is a software-only HMAC simulation.
- The main comparison is the baseline auction vs. the attestation-gated
  auction, over 0/25/50/75/100% compromised drones. Strict exclusion is an
  ablation.
- In the gated policy, trusted drones may receive all tasks, degraded drones
  may receive ordinary tasks only, and untrusted drones receive none.
