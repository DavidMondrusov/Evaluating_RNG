"""Chart that compares two failure experiments on the same presets.

Reads ``runs/<run>/failure-summary.csv`` of every run in two failure results
folders and writes ``failure-comparison.png`` into the second one: the change
in packet loss after the failure with all ToRs active, one dot per failure
seed and a bar at the mean, for each fabric, failure size and experiment.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_failure_comparison.py

compares ``results/presets-2-hosts-per-tor/failures`` with
``results/presets-2-hosts-per-tor/failures-1000-packet-queues``. Give two
other folders as arguments. The runs must be named as
``extra_scripts/failure_presets_config.py`` names them.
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
RESULTS = ROOT / "results" / "presets-2-hosts-per-tor"
DEFAULT_FOLDERS = (RESULTS / "failures", RESULTS / "failures-1000-packet-queues")
LABELS = (
    "First experiment: queues of 50, 50 and 1,000 packets, divisors 10, 4, 2",
    "Second experiment: queues of 1,000 packets, divisors 8.79, 3.67, 1.54",
)
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
FABRICS = {
    "rng": ("RNG", "#257de0"),
    "fat": ("Fat tree", "#f47230"),
    "az": ("Azure Clos", "#00b894"),
}
RUN_NAME = re.compile(r"\d+-(rng|fat|az)-\d+-\d+tor-switch-([\d.]+)pct-seed(\d+)")


def read_changes(folder):
    """Return {(percent, fabric): [change in packet loss per failure seed]}."""
    changes = defaultdict(list)
    for path in sorted(Path(folder).glob("runs/*/failure-summary.csv")):
        fabric, percent, _ = RUN_NAME.fullmatch(path.parent.name).groups()
        with open(path, newline="", encoding="utf-8") as csv_file:
            for row in csv.DictReader(csv_file):
                if row["phase"] == "rerouted" and float(row["active_fraction"]) == 1:
                    changes[float(percent), fabric].append(
                        float(row["packet_loss_change"])
                    )
    return changes


def main():
    folders = [Path(path) for path in sys.argv[1:3]] or list(DEFAULT_FOLDERS)
    experiments = [read_changes(folder) for folder in folders]
    percents = sorted({percent for percent, _ in experiments[1]})
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": TEXT, "ytick.color": MUTED, "text.color": TEXT,
    })
    fig, axes = plt.subplots(
        1, len(percents), figsize=(12, 4.8), sharey=True, squeeze=False
    )
    for ax, percent in zip(axes[0], percents):
        for position, (fabric, (_, color)) in enumerate(FABRICS.items()):
            for index, changes in enumerate(experiments):
                values = changes[percent, fabric]
                x = position + (index - 0.5) * 0.36
                mean = sum(values) / len(values)
                ax.plot([x - 0.13, x + 0.13], [mean, mean], color=color, lw=3)
                ax.scatter(
                    [x] * len(values), values, s=42, zorder=3,
                    color=color if index else "white", edgecolor=color,
                    linewidth=1.5,
                )
                # The mean's value, on the outer side of its bar.
                side = 1 if index else -1
                ax.annotate(
                    f"{mean:+.1f}", (x + side * 0.13, mean),
                    xytext=(side * 4, 0), textcoords="offset points",
                    ha="left" if index else "right", va="center", color=TEXT,
                    fontsize=9,
                )
        ax.set_title(f"{percent:g}% of the switches failed", fontsize=10)
        ax.set_xticks(range(len(FABRICS)))
        ax.set_xticklabels([name for name, _ in FABRICS.values()])
        ax.set_xlim(-0.7, 2.7)
        ax.axhline(0, color=MUTED, lw=0.8)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0][0].set_ylabel("Change in packet loss (percentage points)")
    fig.legend(
        handles=[
            Line2D([], [], ls="", marker="o", ms=7, mfc="white", mec=MUTED,
                   mew=1.5, label=LABELS[0]),
            Line2D([], [], ls="", marker="o", ms=7, mfc=MUTED, mec=MUTED,
                   mew=1.5, label=LABELS[1]),
            Line2D([], [], color=MUTED, lw=3, label="Mean of the failure seeds"),
        ],
        loc="upper center", ncol=1, frameon=False, bbox_to_anchor=(0.5, 0.95),
    )
    fig.suptitle(
        "Change in packet loss after a switch failure, all 96 ToRs active: "
        "one dot per failure seed (lower is better)",
        y=0.995, fontsize=11,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.80))
    out = folders[1] / "failure-comparison.png"
    fig.savefig(out, dpi=160, facecolor="white")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
