"""Render plots/replay_tiers.json (from tools/record_replay.py) as a GIF.

One panel per policy (baseline, strict, tiered), side by side. Same drones,
same TPM-attested tiers, real PX4 SITL + Gazebo positions.

Run in the container:  python tools/render_replay.py
"""
import argparse
import bisect
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle


ROOT = Path(__file__).resolve().parents[1]

TIER_COLOR = {"trusted": "#0ca30c", "degraded": "#fab219", "untrusted": "#d03b3b"}
VISITED = "#cfe3f8"
CELL_EDGE = "#c9c8c2"
SENSITIVE_FILL = "#f3e3e3"
TEXT = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
REACHED_M = 1.5
CELL_SIZE = 8
POLICY_TITLE = {
    "baseline": "Baseline (no checking)",
    "strict": "Strict exclusion",
    "gated": "Tiered (attestation-gated)",
}


def position_at(track, t):
    # Last logged position at or before t.
    index = bisect.bisect_right([sample[0] for sample in track], t) - 1
    return track[max(index, 0)]


def visit_times(tasks, tracks):
    # First time any drone came within REACHED_M of each cell.
    times = {}
    for task in tasks:
        for track in tracks.values():
            for t, east, north, alt in track:
                if alt > 1 and math.hypot(east - task["x"], north - task["y"]) < REACHED_M:
                    times[task["id"]] = min(times.get(task["id"], t), t)
                    break
    return times


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", type=Path, default=ROOT / "plots" / "replay_tiers.json")
    parser.add_argument("--out", type=Path, default=ROOT / "plots" / "replay_tiers.gif")
    parser.add_argument("--speed", type=float, default=2.0, help="playback speed")
    parser.add_argument("--fps", type=int, default=10)
    args = parser.parse_args()

    replay = json.loads(args.replay.read_text(encoding="utf-8"))
    drones = replay["drones"]
    tasks = replay["tasks"]
    policies = [p for p in ("baseline", "strict", "gated") if p in replay["flights"]]

    fig, axes = plt.subplots(1, len(policies), figsize=(6 * len(policies), 6.4), dpi=90)
    fig.patch.set_facecolor("white")
    clock = fig.text(0.5, 0.955, "", ha="center", fontsize=13, color=TEXT)
    fig.text(0.5, 0.015,
             "Replay of PX4 SITL + Gazebo flight telemetry. Trust tiers come from real per-drone TPM quotes.",
             ha="center", fontsize=9, color=TEXT_SECONDARY)

    panels = []
    duration = 0.0
    for ax, policy in zip(axes, policies):
        flight = replay["flights"][policy]
        tracks = flight["tracks"]
        assignments = {int(k): v for k, v in flight["assignments"].items()}
        duration = max(duration, max(track[-1][0] for track in tracks.values() if track))

        ax.set_title(POLICY_TITLE[policy], loc="left", fontsize=12, color=TEXT)
        ax.set_xlim(-7, 47)
        ax.set_ylim(-14, 47)
        ax.set_aspect("equal")
        ax.axis("off")

        cells = {}
        for task in tasks:
            won_by_tampered = drones[str(assignments.get(task["id"], -1))]["role"] == "tampered" \
                if task["id"] in assignments else False
            rect = Rectangle(
                (task["x"] - CELL_SIZE / 2, task["y"] - CELL_SIZE / 2), CELL_SIZE, CELL_SIZE,
                facecolor=SENSITIVE_FILL if task["sensitive"] else "white",
                edgecolor=TIER_COLOR["untrusted"] if won_by_tampered else CELL_EDGE,
                linewidth=1.5 if won_by_tampered else 1,
                linestyle="--" if won_by_tampered else "-",
            )
            ax.add_patch(rect)
            if task["sensitive"]:
                ax.text(task["x"], task["y"], "S", ha="center", va="center",
                        fontsize=8, color=TEXT_SECONDARY)
            cells[task["id"]] = (rect, task)

        drone_artists = {}
        for drone_id, info in drones.items():
            color = TIER_COLOR[info["tier"]]
            (trail,) = ax.plot([], [], color=color, linewidth=1.2, alpha=0.6)
            (marker,) = ax.plot([], [], "o", color=color, markersize=10,
                                markeredgecolor="white", markeredgewidth=2)
            # Short labels: the drones start 2 m apart, so full labels collide.
            # Label above the dot, or below for a drone that starts lower
            # than its neighbours, so labels at the launch area don't collide.
            # Alternate above/below in order of start position (west to east).
            track = tracks.get(drone_id) or [[0, info["x"], info["y"], 0]]
            order = sorted(drones, key=lambda i: (tracks.get(i) or [[0, drones[i]["x"]]])[0][1])
            below = order.index(drone_id) % 2 == 1
            label = ax.annotate(
                f"D{drone_id}", (track[0][1], track[0][2]),
                xytext=(0, -12 if below else 10), textcoords="offset points",
                fontsize=8, color=TEXT_SECONDARY, ha="center", va="center",
            )
            drone_artists[drone_id] = (trail, marker, label)

        roster = "   ".join(f"D{i} {info['tier']}" for i, info in drones.items())
        ax.text(-6, -9, roster, fontsize=9, color=TEXT_SECONDARY)
        won = {i: 0 for i in drones}
        for drone_id in assignments.values():
            won[str(drone_id)] += 1
        ax.text(-6, -12.5, "Tasks won:   " + "   ".join(f"D{i}: {n}" for i, n in won.items()),
                fontsize=9, color=TEXT)

        # Cells won by tampered drones count as abandoned once those drones
        # have landed again without visiting them.
        tampered_with_tasks = [i for i in drones if drones[i]["role"] == "tampered" and won[i]]
        airborne_times = [s[0] for i in tampered_with_tasks for s in tracks.get(i, []) if s[3] > 0.5]
        abandoned_at = max(airborne_times) if airborne_times else math.inf
        abandoned = sum(won[i] for i in tampered_with_tasks)

        counter = ax.text(46, 50.5, "", fontsize=10, color=TEXT, ha="right")
        panels.append({
            "abandoned": abandoned,
            "abandoned_at": abandoned_at,
            "tracks": tracks,
            "cells": cells,
            "visits": visit_times(tasks, tracks),
            "drones": drone_artists,
            "counter": counter,
        })

    fig.legend(
        handles=[
            *(Line2D([], [], marker="o", linestyle="", color=c, markersize=9, label=f"{tier} drone")
              for tier, c in TIER_COLOR.items()
              if any(info["tier"] == tier for info in drones.values())),
            Line2D([], [], marker="o", linestyle="", color=TEXT_SECONDARY, markersize=9,
                   markerfacecolor="white", markeredgewidth=2, label="in the air"),
            Patch(facecolor=SENSITIVE_FILL, edgecolor=CELL_EDGE, label="S = sensitive cell"),
            Patch(facecolor=VISITED, edgecolor=CELL_EDGE, label="cell visited"),
            Patch(facecolor="white", edgecolor=TIER_COLOR["untrusted"], linestyle="--",
                  label="won by tampered drone"),
        ],
        loc="lower center", ncol=6, frameon=False, fontsize=9, bbox_to_anchor=(0.5, 0.04),
    )
    fig.subplots_adjust(left=0.02, right=0.98, top=0.88, bottom=0.14, wspace=0.05)

    frame_dt = args.speed / args.fps
    frames = int(duration / frame_dt) + args.fps  # hold the last second

    def update(frame):
        t = min(frame * frame_dt, duration)
        clock.set_text(f"t = {t:4.1f} s   ({args.speed:g}× speed)")
        artists = [clock]
        for panel in panels:
            for task_id, (rect, task) in panel["cells"].items():
                visited = panel["visits"].get(task_id, math.inf) <= t
                if visited:
                    rect.set_facecolor(VISITED)
            for drone_id, (trail, marker, label) in panel["drones"].items():
                track = panel["tracks"].get(drone_id) or []
                if not track:
                    continue
                past = [s for s in track if s[0] <= t] or track[:1]
                trail.set_data([s[1] for s in past], [s[2] for s in past])
                _, east, north, alt = position_at(track, t)
                marker.set_data([east], [north])
                # Hollow marker while airborne, so a hovering drone that
                # visits nothing still shows that it took off.
                airborne = alt > 0.5
                marker.set_markerfacecolor("white" if airborne else trail.get_color())
                marker.set_markeredgecolor(trail.get_color() if airborne else "white")
                label.xy = (east, north)
                # Show the tampered drone's altitude while airborne: climbing
                # straight up and hovering is otherwise invisible from above.
                show_alt = airborne and drones[drone_id]["role"] == "tampered"
                label.set_text(f"D{drone_id} ↑{alt:.0f} m" if show_alt else f"D{drone_id}")
                artists += [trail, marker, label]
            done = sum(1 for v in panel["visits"].values() if v <= t)
            text = f"Cells visited: {done}/{len(tasks)}"
            if t >= panel["abandoned_at"]:
                text += f"   Abandoned: {panel['abandoned']}"
            panel["counter"].set_text(text)
            artists.append(panel["counter"])
        return artists

    animation = FuncAnimation(fig, update, frames=frames, blit=False)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    animation.save(args.out, writer=PillowWriter(fps=args.fps))
    plt.close(fig)
    print(f"wrote {args.out} ({frames} frames, {args.out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
