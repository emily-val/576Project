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
# Clear stale per-instance params/logs and any orphaned sim processes.
pkill -x px4 2>/dev/null || true
pkill -f "gz sim" 2>/dev/null || true
rm -rf "${XDG_DATA_HOME:-$HOME/.local/share}/px4/rootfs"

trap 'pkill -x px4 2>/dev/null; pkill -f "gz sim" 2>/dev/null' EXIT INT TERM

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

echo "all $N drones started; logs in $LOG_DIR"
# wait
# Monitor each PX4 process and record its exit status.
# Wait for each launcher wrapper and report its exit status.
failed=0

for (( i = 0; i < N; i++ )); do
    pid=$(cat "$LOG_DIR/px4_${i}.pid")

    if wait "$pid"; then
        status=0
    else
        status=$?
    fi

    echo "Drone $i launcher exited with status $status"

    if (( status != 0 )); then
        failed=1
        echo "Inspect $LOG_DIR/px4_${i}.log"
    fi
done

if (( failed != 0 )); then
    echo "At least one PX4 launcher exited unsuccessfully."
else
    echo "All PX4 launchers exited successfully."
fi