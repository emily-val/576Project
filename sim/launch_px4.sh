#!/usr/bin/env bash
# Launch N headless x500 drones in one Gazebo world.
# Instance i -> MAVLink offboard port 14540+i, MAV_SYS_ID i+1. Max 10 (port cap 14549).
set -euo pipefail

N=${1:-${NUM_DRONES:-1}}
PX4=${PX4:-/opt/px4-gazebo/bin/px4-gazebo}
LOG_DIR=${LOG_DIR:-/workspace/logs}
export HEADLESS=1
export PX4_SIM_SPEED_FACTOR=1   # keep 1: attestation timing is wall-clock

if (( N < 1 || N > 10 )); then
    echo "N must be 1..10 (got $N)" >&2
    exit 1
fi

mkdir -p "$LOG_DIR"
: > "$LOG_DIR/launcher.log"

# Clean up PX4 and Gazebo when the launcher stops.
cleanup() {
    pkill -x px4 2>/dev/null || true
    pkill -f "gz sim" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 0' INT TERM

# Remove stale PX4 processes and instance data.
pkill -x px4 2>/dev/null || true
pkill -f "gz sim" 2>/dev/null || true
rm -rf "${XDG_DATA_HOME:-$HOME/.local/share}/px4/rootfs"

# for (( i = 0; i < N; i++ )); do
#     x=$(( (i % 4) * 2 ))
#     y=$(( (i / 4) * 2 ))
#     # Instance 0 starts gz-server; the rest attach to it. PX4 checks whether
#     # PX4_GZ_STANDALONE is set at all, so it must be absent (not 0) for instance 0.
#     standalone=()
#     if (( i > 0 )); then standalone=(PX4_GZ_STANDALONE=1); fi
#     env -u PX4_GZ_STANDALONE "${standalone[@]}" PX4_SYS_AUTOSTART=4001 PX4_SIM_MODEL=gz_x500 \
#         PX4_GZ_MODEL_POSE="$x,$y" \
#         "$PX4" -i "$i" -d > "$LOG_DIR/px4_$i.log" 2>&1 &
#     pid=$!
#     echo "$pid" > "$LOG_DIR/px4_${i}.pid"
#     echo "started drone $i (pid $pid, port $((14540 + i)), pose $x,$y)"
#     echo "started drone $i (port $((14540 + i)), pose $x,$y)"
#     if (( i == 0 )); then sleep 10; else sleep 3; fi
# done
# Track each PX4 process and capture its exit status.
for (( i = 0; i < N; i++ )); do
    x=$(( (i % 4) * 2 ))
    y=$(( (i / 4) * 2 ))

    # Instance 0 starts gz-server; the rest attach to it.
    standalone=()
    if (( i > 0 )); then
        standalone=(PX4_GZ_STANDALONE=1)
    fi

    rm -f "$LOG_DIR/px4_${i}.exit"

    (
        # Capture the actual command status without letting set -e skip it.
        if env -u PX4_GZ_STANDALONE "${standalone[@]}" \
            PX4_SYS_AUTOSTART=4001 \
            PX4_SIM_MODEL=gz_x500 \
            PX4_GZ_MODEL_POSE="$x,$y" \
            "$PX4" -i "$i" -d \
            > "$LOG_DIR/px4_${i}.log" 2>&1; then
            status=0
        else
            status=$?
        fi

        echo "$status" > "$LOG_DIR/px4_${i}.exit"
        echo "PX4 instance $i exited with status $status" \
            >> "$LOG_DIR/launcher.log"
        exit "$status"
    ) &

    pid=$!
    echo "$pid" > "$LOG_DIR/px4_${i}.pid"
    echo "started drone $i (pid $pid, port $((14540 + i)), pose $x,$y)"

    if (( i == 0 )); then
        sleep 10
    else
        sleep 3
    fi
done

# Check all drones before reporting startup success.
failed=0

for (( i = 0; i < N; i++ )); do
    pid=$(cat "$LOG_DIR/px4_${i}.pid")
    exit_file="$LOG_DIR/px4_${i}.exit"

    if [[ -f "$exit_file" ]]; then
        status=$(cat "$exit_file")
        echo "ERROR: Drone $i exited during startup (status $status)"
        failed=1
    elif ! kill -0 "$pid" 2>/dev/null; then
        echo "ERROR: Drone $i launcher is no longer running"
        failed=1
    fi
done

if (( failed != 0 )); then
    echo "Startup failed. Check $LOG_DIR/px4_*.log"
    exit 1
fi

echo "STARTUP COMPLETE: all $N drone launchers are running."
echo "Monitoring drone processes; logs in $LOG_DIR"

# Keep the container alive and detect unexpected process exits.
while true; do
    for (( i = 0; i < N; i++ )); do
        pid=$(cat "$LOG_DIR/px4_${i}.pid")
        exit_file="$LOG_DIR/px4_${i}.exit"

        if [[ -f "$exit_file" ]]; then
            status=$(cat "$exit_file")
            echo "ERROR: Drone $i exited with status $status"
            echo "Stopping the remaining swarm."
            exit 1
        elif ! kill -0 "$pid" 2>/dev/null; then
            echo "ERROR: Drone $i launcher disappeared unexpectedly."
            exit 1
        fi
    done

    sleep 1
done