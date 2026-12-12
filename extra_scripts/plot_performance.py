"""Charts of the performance test: one panel per traffic pattern and fabric.

Reads ``runs/<run>/results.json`` of every run in a performance results
folder and writes three charts into that folder:

- ``performance-ratio.png``: the measured oversubscription ratio of the worst
  pair of ToRs against the share of active ToRs,
- ``performance-loss.png``: the packet loss over all traffic,
- ``performance-levels.png``: both values with all ToRs active against the
  load level, one line per fabric.

A load level is the rate a fabric is offered, as a multiple of the rate of
its passing divisor. The first load sweep of a run is level 1. In the first
two charts each line is one load level.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_performance.py

uses ``results/presets-2-hosts-per-tor/performance``. Give another folder as
the first argument. The runs must be named ``<position>-<fabric>-<preset
number>-<pattern>``, as in ``configs/experiment-config.performance-presets.json``.
"""

import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FOLDER = ROOT / "results" / "presets-2-hosts-per-tor" / "performance"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
# One hue from light to dark: a higher load level is darker.
SHADES = ["#a9cdf5", "#5fa3ea", "#1f6fd0", "#0d3f80"]
FABRICS = {"rng": "RNG", "fat": "Fat tree", "az": "Azure Clos"}
FABRIC_COLORS = {
    "rng": ("RNG", "#257de0"),
    "fat": ("Fat tree", "#f47230"),
    "az": ("Azure Clos", "#00b894"),
}
PATTERNS = {"matching": "Matching", "hub": "Hub", "clique": "Clique"}
RUN_NAME = re.compile(r"\d+-(rng|fat|az)-\d+-(matching|hub|clique)")
CHARTS = (
    ("performance-ratio.png", "oversubscription_ratio",
     "Measured oversubscription ratio of the worst pair of ToRs"),
    ("performance-loss.png", "packet_loss_percent", "Packet loss (%)"),
)


def read_runs(folder):
    """Return {(pattern, fabric): [(load level, ToR count, measurements)]}."""
    runs = {}
    for path in sorted(Path(folder).glob("runs/*/results.json")):
        fabric, pattern = RUN_NAME.fullmatch(path.parent.name).groups()
        sweeps = json.loads(path.read_text(encoding="utf-8"))["experiments"]
        baseline = sweeps[0]["parameters"]["rate_divisor"]
        runs[pattern, fabric] = [
            (
                # The divisors are rounded, so 3.67 / 1.83 is 2.005.
                round(baseline / sweep["parameters"]["rate_divisor"], 1),
                sweep["leaf_count"],
                sweep["measurements"],
            )
            for sweep in sweeps
        ]
    return runs


def plot_levels(runs, out):
    """Compare the fabrics at each load level, with all ToRs active."""
    fig, axes = plt.subplots(
        len(CHARTS), len(PATTERNS), figsize=(12, 7.5), sharex=True,
        sharey="row", squeeze=False,
    )
    handles = {}
    for row, (_, key, label) in enumerate(CHARTS):
        for col, (pattern, pattern_title) in enumerate(PATTERNS.items()):
            ax = axes[row][col]
            if key == "oversubscription_ratio":
                (line,) = ax.plot(
                    [1, 3], [1, 3], color=MUTED, lw=1, ls="--", zorder=1
                )
                handles["The level that was set"] = line
            tors = None
            for fabric, (name, color) in FABRIC_COLORS.items():
                points = []
                for level, tors, measurements in runs.get((pattern, fabric), []):
                    full = [m for m in measurements if m["active_fraction"] == 1]
                    if full and full[0][key] is not None:
                        points.append((level, full[0][key]))
                if points:
                    (line,) = ax.plot(
                        *zip(*points), color=color, lw=2, marker="o", ms=7,
                        mec="white", mew=1.5,
                    )
                    handles[name] = line
            if row == 0:
                ax.set_title(f"{pattern_title} ({tors} ToRs)", fontsize=10)
            ax.set_xticks([1, 1.5, 2, 3])
            ax.set_xticklabels(["1", "1.5", "2", "3"])
            ax.set_xlim(0.85, 3.15)
            ax.grid(axis="y", color=GRID, lw=0.8)
            ax.set_axisbelow(True)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
        axes[row][0].set_ylabel(label, fontsize=9)
    for ax in axes[-1]:
        ax.set_xlabel("Load level")
    order = [name for name, _ in FABRIC_COLORS.values()] + ["The level that was set"]
    fig.legend(
        [handles[name] for name in order if name in handles],
        [name for name in order if name in handles],
        loc="upper center", ncol=4, frameon=False, bbox_to_anchor=(0.5, 0.935),
    )
    fig.suptitle(
        "The three fabrics at the same load level, all ToRs active "
        "(lower is better)\nLoad level: the offered rate as a multiple of "
        "the fabric's passing rate",
        y=0.995, fontsize=11,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    fig.savefig(out, dpi=160, facecolor="white")
    plt.close(fig)
    print(f"wrote {out}")


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER
    runs = read_runs(folder)
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
    plot_levels(runs, folder / "performance-levels.png")
    for file_name, key, label in CHARTS:
        fig, axes = plt.subplots(
            len(PATTERNS), len(FABRICS), figsize=(12, 9.5), sharex=True,
            sharey=True, squeeze=False,
        )
        handles = {}
        for row, (pattern, pattern_title) in enumerate(PATTERNS.items()):
            for col, (fabric, fabric_title) in enumerate(FABRICS.items()):
                ax = axes[row][col]
                tors = None
                for index, (level, tors, measurements) in enumerate(
                    runs.get((pattern, fabric), [])
                ):
                    points = [
                        (100 * m["active_fraction"], m[key])
                        for m in measurements
                        if m[key] is not None
                    ]
                    (line,) = ax.plot(
                        *zip(*points), color=SHADES[index], lw=2, marker="o",
                        ms=6, mec="white", mew=1.5,
                    )
                    handles[f"{level:g} times the passing rate"] = line
                ax.set_title(
                    f"{pattern_title}, {fabric_title}"
                    + (f" ({tors} ToRs)" if tors else ""),
                    fontsize=10,
                )
                ax.set_xticks([12.5, 25, 50, 75, 100])
                ax.set_xticklabels(["12.5", "25", "50", "75", "100"])
                ax.grid(axis="y", color=GRID, lw=0.8)
                ax.set_axisbelow(True)
                for side in ("top", "right"):
                    ax.spines[side].set_visible(False)
            axes[row][0].set_ylabel(label if row == 1 else "")
        for ax in axes[-1]:
            ax.set_xlabel("Active ToRs (%)")
        fig.legend(
            handles.values(), handles.keys(), title="Offered rate",
            loc="upper center", ncol=len(handles), frameon=False,
            bbox_to_anchor=(0.5, 0.965),
        )
        fig.suptitle(
            f"{label}, by traffic pattern and fabric (lower is better)",
            y=0.995, fontsize=11,
        )
        fig.tight_layout(rect=(0, 0, 1, 0.92))
        out = folder / file_name
        fig.savefig(out, dpi=160, facecolor="white")
        plt.close(fig)
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
