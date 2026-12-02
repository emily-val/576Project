"""Plot experiment_results.csv into PNGs for the README and slides.

Run in the container:  python tools/plot_results.py
Writes plots/*.png and prints a summary table (including quote overhead).
"""
import argparse
import csv
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # no display in the container
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]

# One fixed color per policy, the same in every figure.
POLICY_STYLE = {
    "gated": {"color": "#2a78d6", "label": "Tiered (gated)"},
    "baseline": {"color": "#eb6834", "label": "Baseline (no checking)"},
    "strict": {"color": "#1baf7a", "label": "Strict exclusion"},
}
TEXT = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"


def load_rows(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def group(rows, series, x_column, metric, skip_unflown=False):
    # {policy: {x: [values over reps]}} for one series.
    grouped = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row["series"] != series:
            continue
        # A run where no drone was allowed any task has 0 s completion
        # time; plotting it would make it look like the fastest run.
        if skip_unflown and float(row["coverage"]) == 0:
            continue
        grouped[row["policy"]][int(row[x_column])].append(float(row[metric]))
    return grouped


def style_axes(ax, title, xlabel, ylabel):
    ax.set_title(title, loc="left", fontsize=13, color=TEXT, pad=12)
    ax.set_xlabel(xlabel, color=TEXT_SECONDARY)
    ax.set_ylabel(ylabel, color=TEXT_SECONDARY)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_SECONDARY, length=0)


def line_plot(rows, series, x_column, metric, title, xlabel, ylabel, out,
              percent=False, policies=None, skip_unflown=False, note=None):
    grouped = group(rows, series, x_column, metric, skip_unflown)
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    end_labels = []

    for policy, style in POLICY_STYLE.items():
        if policy not in grouped or (policies and policy not in policies):
            continue
        xs = sorted(grouped[policy])
        scale = 100 if percent else 1
        means = [statistics.mean(grouped[policy][x]) * scale for x in xs]
        spreads = [statistics.pstdev(grouped[policy][x]) * scale for x in xs]

        ax.errorbar(
            xs, means, yerr=spreads,
            color=style["color"], linewidth=2, marker="o", markersize=8,
            markeredgecolor="white", markeredgewidth=2,
            elinewidth=1, capsize=0, label=style["label"],
        )
        end_labels.append([xs[-1], means[-1], style["label"].split(" (")[0]])

    style_axes(ax, title, xlabel, ylabel)
    ax.set_xticks(sorted({x for policy in grouped.values() for x in policy}))
    if percent:
        ax.set_ylim(-5, 105)
    else:
        ax.set_ylim(bottom=0)

    # Direct label at the end of each line, in text color. Labels that
    # end at the same point are stacked instead of drawn on top of each other.
    y_span = ax.get_ylim()[1] - ax.get_ylim()[0]
    end_labels.sort(key=lambda label: label[1])
    offsets = [0] * len(end_labels)
    for i in range(1, len(end_labels)):
        same_x = end_labels[i][0] == end_labels[i - 1][0]
        close_y = abs(end_labels[i][1] - end_labels[i - 1][1]) < 0.05 * y_span
        if same_x and close_y:
            offsets[i] = offsets[i - 1] + 11
    for (x, y, text), offset in zip(end_labels, offsets):
        ax.annotate(
            text, (x, y), xytext=(8, offset), textcoords="offset points",
            va="center", fontsize=9, color=TEXT_SECONDARY,
        )

    if note:
        fig.text(0.01, 0.01, note, fontsize=8, color=TEXT_SECONDARY)
    ax.margins(x=0.12)
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT_SECONDARY, loc="best")
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)
    print(f"wrote {out}")


def print_summary(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["series"], int(row["drifted"]), int(row["tampered"]), row["policy"])].append(row)

    print()
    print(f"{'series':6} {'drift':>5} {'tamp':>4} {'policy':9} {'coverage':>8} {'time_s':>7} {'exposed':>7} {'detected':>8}")
    for (series, drifted, tampered, policy), group_rows in sorted(grouped.items()):
        def mean(column):
            return statistics.mean(float(row[column]) for row in group_rows)
        print(
            f"{series:6} {drifted:5} {tampered:4} {policy:9} "
            f"{mean('coverage') * 100:7.0f}% {mean('completion_time_s'):7.1f} "
            f"{mean('sensitive_exposure'):7.2f} {mean('tampered_untrusted'):5.1f}/{tampered}"
        )

    attest_ms = [float(row["attest_ms_per_drone"]) for row in rows]
    quote_bytes = [float(row["quote_bytes"]) for row in rows]
    print()
    print(f"Attestation per drone (challenge + quote + verify): "
          f"{statistics.mean(attest_ms):.1f} ms mean, {max(attest_ms):.1f} ms max")
    print(f"Quote size: {statistics.mean(quote_bytes):.0f} bytes")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=Path, default=ROOT / "experiment_results.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "plots")
    args = parser.parse_args()

    rows = load_rows(args.csv)
    args.out.mkdir(exist_ok=True)

    # Series A: 0/2/4/6/8 tampered drones out of 8, no drift.
    line_plot(
        rows, "A", "tampered", "coverage",
        "Tampered drones abandon tasks only without attestation",
        "Tampered drones (of 8)", "Area coverage (%)",
        args.out / "a_coverage.png", percent=True,
    )
    line_plot(
        rows, "A", "tampered", "sensitive_exposure",
        "Sensitive tasks given to drones that aren't trusted",
        "Tampered drones (of 8)", "Sensitive tasks exposed (of 5)",
        args.out / "a_exposure.png",
    )

    # Series B: k drifted + k tampered, k = 1..4.
    line_plot(
        rows, "B", "drifted", "completion_time_s",
        "Keeping drifted drones finishes the mission sooner",
        "Drifted drones = tampered drones (of 8)", "Estimated completion time (s)",
        args.out / "b_completion_time.png", policies={"gated", "strict"},
        skip_unflown=True,
        note="Strict has no point at 4: with 4 tampered and 4 drifted, no drone is trusted, so nothing is flown.",
    )
    line_plot(
        rows, "B", "drifted", "coverage",
        "Coverage with drifted and tampered drones",
        "Drifted drones = tampered drones (of 8)", "Area coverage (%)",
        args.out / "b_coverage.png", percent=True,
    )

    print_summary(rows)

    flights_csv = ROOT / "flight_results.csv"
    if flights_csv.exists():
        flight_plot(load_rows(flights_csv), args.out / "flight_time.png")


def flight_plot(rows, out):
    # Gated flights only: measured PX4/Gazebo completion time vs the
    # route-length estimate run_experiments.py uses.
    measured = defaultdict(list)
    estimated = defaultdict(list)
    coverage = defaultdict(list)
    for row in rows:
        if row["policy"] != "gated":
            continue
        tampered = int(row["tampered"])
        coverage[tampered].append(float(row["coverage"]))
        if row["completion_time_s"]:
            measured[tampered].append(float(row["completion_time_s"]))
            estimated[tampered].append(float(row["est_completion_time_s"]))

    xs = sorted(measured)
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    ax.errorbar(
        xs, [statistics.mean(measured[x]) for x in xs],
        yerr=[statistics.pstdev(measured[x]) for x in xs],
        color=POLICY_STYLE["gated"]["color"], linewidth=2, marker="o", markersize=8,
        markeredgecolor="white", markeredgewidth=2, elinewidth=1,
        label="Measured (PX4 SITL + Gazebo)",
    )
    ax.plot(
        xs, [statistics.mean(estimated[x]) for x in xs],
        color=TEXT_SECONDARY, linewidth=2, linestyle="--", marker="o", markersize=8,
        markeredgecolor="white", markeredgewidth=2, label="Estimated (route length / 5 m/s)",
    )
    for x in xs:
        ax.annotate(
            f"{statistics.mean(coverage[x]) * 100:.0f}% covered",
            (x, statistics.mean(measured[x])), xytext=(0, 12), textcoords="offset points",
            ha="center", fontsize=8, color=TEXT_SECONDARY,
        )

    style_axes(ax, "Real flights take longer than the estimate, same trend",
               "Tampered drones (of 4), tiered policy", "Completion time (s)")
    ax.set_xticks(xs)
    ax.set_ylim(bottom=0)
    ax.margins(x=0.15, y=0.2)
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT_SECONDARY, loc="upper left")
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)
    print(f"wrote {out}")

    print()
    print(f"{'tamp':>4} {'policy':9} {'coverage':>8} {'measured_s':>10} {'estimated_s':>11}")
    by_key = defaultdict(list)
    for row in rows:
        by_key[(int(row["tampered"]), row["policy"])].append(row)
    for (tampered, policy), group_rows in sorted(by_key.items()):
        times = [float(r["completion_time_s"]) for r in group_rows if r["completion_time_s"]]
        ests = [float(r["est_completion_time_s"]) for r in group_rows if r["est_completion_time_s"]]
        cov = statistics.mean(float(r["coverage"]) for r in group_rows) * 100
        print(f"{tampered:4} {policy:9} {cov:7.0f}% "
              f"{statistics.mean(times) if times else float('nan'):10.1f} "
              f"{statistics.mean(ests) if ests else float('nan'):11.1f}")


if __name__ == "__main__":
    main()
