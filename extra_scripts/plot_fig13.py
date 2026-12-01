"""Our version of the paper's Figure 13 with even splits (plain ECMP).

Reads the JSON written by extra_scripts/even_split_patterns.py for the fat
tree (ECMP) and RNG (Spraypoint), 960 ToRs each, worst-case 3:1 designs.
Lines = mean over matrices, band = min..max. Lower is better.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_fig13.py \
        ~/rng-oversubscription/fig13-fattree-960.json \
        ~/rng-oversubscription/fig13-rng-960.json docs/fig13-even-split.png
"""

import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BLUE, ORANGE = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def series(path, pattern):
    rows = [r for r in json.load(open(path))["rows"] if r["pattern"] == pattern]
    return ([r["fraction"] for r in rows], [r["mean"] for r in rows],
            [min(r["values"]) for r in rows], [max(r["values"]) for r in rows])


def main():
    fat_tree, rng_file, out = sys.argv[1:4]
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), sharey=True)
    for ax, pattern in zip(axes, ["clique", "hubs", "matching"]):
        for path, color, marker, label in (
            (fat_tree, BLUE, "o", "Fat tree, plain ECMP"),
            (rng_file, ORANGE, "s", "RNG + Spraypoint, plain ECMP"),
        ):
            x, mean, low, high = series(path, pattern)
            ax.fill_between(x, low, high, color=color, alpha=0.18, lw=0)
            ax.plot(x, mean, color=color, lw=2, marker=marker, ms=6,
                    mec="white", mew=1.5, label=label)
        ax.set_title(f"Traffic pattern: {pattern}", fontsize=10)
        ax.set_xlabel("Active fraction (f)")
        ax.set_xlim(0, 1.02)
        ax.set_ylim(0, 12)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].set_ylabel("Oversubscription ratio (lower is better)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=2, frameon=False,
               bbox_to_anchor=(0.5, 0.98))
    fig.suptitle("960 ToRs, both designed for worst-case 3:1 - even-split "
                 "calculation (the paper's Figure 13 uses the LP best case)",
                 y=1.04, fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
