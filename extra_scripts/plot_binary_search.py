"""Chart of the passing rate divisors found by the binary search.

Reads ``runs/<run>/results.json`` of every run in a binary search results
folder and writes ``passing-divisors.png`` into that folder: one panel per
traffic pattern, one bar per fabric. The RNG's bar is the mean of its random
graphs, and each graph is a dot. The dashed line is the divisor that the host
links alone need.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_binary_search.py

uses ``results/presets-2-hosts-per-tor/binary-search``. Give another folder
as the first argument. The runs must be named as in
``configs/experiment-config.binary-search-baseline.json``.
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FOLDER = ROOT / "results" / "presets-2-hosts-per-tor" / "binary-search"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
FABRICS = {
    "rng": ("RNG", "#257de0"),
    "fat": ("Fat tree", "#f47230"),
    "az": ("Azure Clos", "#00b894"),
}
PATTERNS = {"matching": "Matching", "hub": "Hub", "clique": "Clique"}
# A run with another queue length is named ...-queue50 and is left out.
RUN_NAME = re.compile(r"\d+-(rng|fat|az)-\d+-(?:graph\d+-)?(matching|hub|clique)")


def read_runs(folder):
    """Return {pattern: {fabric: [passing divisors]}} and host link divisors."""
    divisors = defaultdict(lambda: defaultdict(list))
    host_link = {}
    for path in sorted(Path(folder).glob("runs/*/results.json")):
        found = RUN_NAME.fullmatch(path.parent.name)
        if not found:
            continue
        fabric, pattern = found.groups()
        result = json.loads(path.read_text(encoding="utf-8"))
        matrix = result["experiments"][0]["matrices"][0]
        divisors[pattern][fabric].append(matrix["passing_divisor"])
        host_link[pattern] = matrix["host_link_divisor"]
    return divisors, host_link


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER
    divisors, host_link = read_runs(folder)
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": TEXT, "ytick.color": MUTED, "text.color": TEXT,
    })
    fig, axes = plt.subplots(1, len(PATTERNS), figsize=(12, 4.4))
    for ax, (pattern, title) in zip(axes, PATTERNS.items()):
        highest = 0
        for position, (fabric, (name, color)) in enumerate(FABRICS.items()):
            values = divisors[pattern][fabric]
            mean = sum(values) / len(values)
            highest = max(highest, *values)
            ax.bar(position, mean, width=0.6, color=color)
            if len(values) > 1:
                ax.scatter(
                    [position] * len(values), values, s=36, color="white",
                    edgecolor=TEXT, linewidth=1.2, zorder=3,
                )
            ax.annotate(
                f"{mean:.0f}" if mean >= 100 else f"{mean:.2f}",
                (position, max(values)), xytext=(0, 6),
                textcoords="offset points", ha="center", color=TEXT,
            )
        ax.axhline(host_link[pattern], color=TEXT, lw=1, ls="--")
        ax.set_title(
            f"{title}\ndashed: the host links alone need "
            f"{host_link[pattern]:g}",
            fontsize=10,
        )
        ax.set_xticks(range(len(FABRICS)))
        ax.set_xticklabels([name for name, _ in FABRICS.values()])
        ax.set_xlim(-0.5, 2.5)
        ax.set_ylim(0, highest * 1.18)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].set_ylabel("Passing rate divisor")
    fig.suptitle(
        "Smallest rate divisor at which every pair of ToRs gets its traffic "
        "(lower is better)\nRNG: mean of its random graphs, one dot per graph",
        fontsize=11,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    out = folder / "passing-divisors.png"
    fig.savefig(out, dpi=160, facecolor="white")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
