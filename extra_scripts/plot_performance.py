"""Charts of the performance test: one panel per traffic pattern and fabric.

Reads ``runs/<run>/results.json`` of every run in a performance results
folder and writes two charts into that folder:

- ``performance-ratio.png``: the measured oversubscription ratio of the worst
  pair of ToRs against the share of active ToRs,
- ``performance-loss.png``: the packet loss over all traffic.

Each line is one load level: the rate a fabric is offered, as a multiple of
the rate of its passing divisor. The first load sweep of a run is level 1.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_performance.py

uses ``results/presets-2-hosts-per-tor/performance``. Give another folder as
the first argument. The runs must be named ``<position>-<fabric>-<preset
number>-<pattern>``, as in ``experiment-config.performance-presets.json``.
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


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER
    runs = read_runs(folder)
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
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
