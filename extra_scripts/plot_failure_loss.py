"""Chart of packet loss before and after a switch failure, per fabric.

Reads ``runs/<run>/failure-summary.csv`` of every run in a failure results
folder and writes ``failure-loss.png`` into that folder: one row of panels
per failure size, one panel per fabric, packet loss against the number of
active ToRs. Every panel has the same packet loss axis.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_failure_loss.py

uses ``results/presets-2-hosts-per-tor/failures``. Give another folder as the
first argument. The runs must be named as
``extra_scripts/failure_presets_config.py`` names them and have one ToR count.
"""

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FOLDER = ROOT / "results" / "presets-2-hosts-per-tor" / "failures"
BLUE, ORANGE = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
FABRICS = {"rng": "RNG", "fat": "Fat tree", "az": "Azure Clos"}
RUN_NAME = re.compile(r"\d+-(rng|fat|az)-\d+-(\d+)tor-switch-([\d.]+)pct-seed(\d+)")


def read_runs(folder):
    """Return the ToR count and {(percent, fabric): {seed: {phase: points}}}.

    The points of a phase are (active ToRs, packet loss in percent) pairs.
    """
    runs = defaultdict(dict)
    tor_counts = set()
    for path in sorted(Path(folder).glob("runs/*/failure-summary.csv")):
        fabric, tors, percent, seed = RUN_NAME.fullmatch(path.parent.name).groups()
        tor_counts.add(int(tors))
        phases = defaultdict(list)
        with open(path, newline="", encoding="utf-8") as csv_file:
            for row in csv.DictReader(csv_file):
                phases[row["phase"]].append(
                    (
                        round(float(row["active_fraction"]) * int(tors)),
                        float(row["packet_loss_percent"]),
                    )
                )
        runs[float(percent), fabric][int(seed)] = phases
    if len(tor_counts) != 1:
        raise SystemExit(f"{folder}: expected runs of one ToR count, found {sorted(tor_counts)}")
    return tor_counts.pop(), runs


def mean_line(seeds, phase):
    """Return the active ToR counts and the mean packet loss over the seeds."""
    points = defaultdict(list)
    for phases in seeds.values():
        for tors, loss in phases[phase]:
            points[tors].append(loss)
    x = sorted(points)
    return x, [sum(points[t]) / len(points[t]) for t in x]


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER
    tors, runs = read_runs(folder)
    percents = sorted({percent for percent, _ in runs})
    seed_count = max(len(seeds) for seeds in runs.values())
    highest = max(
        loss
        for seeds in runs.values()
        for phases in seeds.values()
        for points in phases.values()
        for _, loss in points
    )
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
    fig, axes = plt.subplots(
        len(percents), len(FABRICS), figsize=(12, 3.4 * len(percents)),
        sharex=True, sharey=True, squeeze=False,
    )
    for row, percent in enumerate(percents):
        for col, (fabric, title) in enumerate(FABRICS.items()):
            ax = axes[row][col]
            seeds = runs[percent, fabric]
            for phases in seeds.values():
                x, y = zip(*phases["rerouted"])
                ax.plot(x, y, color=ORANGE, lw=1, alpha=0.45)
            x, y = mean_line(seeds, "rerouted")
            ax.plot(x, y, color=ORANGE, lw=2, marker="s", ms=6, mec="white", mew=1.5)
            ax.annotate(f"{y[-1]:.1f}%", (x[-1], y[-1]), xytext=(0, 8),
                        textcoords="offset points", ha="center", color=TEXT)
            x, y = mean_line(seeds, "intact")
            ax.plot(x, y, color=BLUE, lw=2, marker="o", ms=6, mec="white", mew=1.5)
            ax.set_title(f"{title}, {percent:g}% of the switches failed", fontsize=10)
            ax.set_xticks(x)
            ax.set_xlim(0, tors * 1.08)
            ax.set_ylim(-0.05 * highest, 1.15 * highest)
            ax.grid(axis="y", color=GRID, lw=0.8)
            ax.set_axisbelow(True)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
        axes[row][0].set_ylabel("Packet loss (%)")
    for ax in axes[-1]:
        ax.set_xlabel(f"Active ToRs (of {tors})")
    fig.legend(
        handles=[
            Line2D([], [], color=BLUE, lw=2, marker="o", ms=6, mec="white", mew=1.5,
                   label=f"Before the failure, mean of {seed_count} failure seeds"),
            Line2D([], [], color=ORANGE, lw=2, marker="s", ms=6, mec="white", mew=1.5,
                   label=f"After the failure, mean of {seed_count} failure seeds"),
            Line2D([], [], color=ORANGE, lw=1, alpha=0.45,
                   label="After the failure, each failure seed"),
        ],
        loc="upper center", ncol=3, frameon=False, bbox_to_anchor=(0.5, 0.955),
    )
    fig.suptitle(
        f"Packet loss before and after a switch failure, {tors} ToRs per fabric "
        "(lower is better)",
        y=0.99, fontsize=11,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    out = folder / "failure-loss.png"
    fig.savefig(out, dpi=160, facecolor="white")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
