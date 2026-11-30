"""Our version of the paper's Figure 11: RNG oversubscription ratio vs n, d, p, h.

Lines: Model 7.3 (paper's formula), our even-split (plain ECMP) calculator,
and Mininet real traffic (rate search, worst of 3 matchings, failed flows
ignored). LP = solved max-concurrent-flow, worst matching
(3 matchings at the default point n=500 d=23 p=4 h=2, 1 elsewhere; LP for
d=40, d=50 still missing: over 8 h each). Lower is better.

LP results: ~/rng-oversubscription/lp-n<n>-d<d>-p<p>-h<h>.json

Values come from these result folders (see OVERSUBSCRIPTION-FINDINGS.md):
  p: test-results/batch-20261129T212624155076Z-experiment-config.fig11-p
  h: test-results/batch-20261129T222405757485Z-experiment-config.fig11-h
  n: test-results/batch-20261129T232632407895Z-experiment-config.fig11-n
  d: test-results/batch-20261130T020315630016Z-experiment-config.fig11-d
  default point n=500 d=23 p=4 h=2:
     test-results/batch-20261129T191221393455Z-experiment-config.rng-rate-search-n500

Needs matplotlib (not in the Mininet env):
    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_fig11.py out.png
"""

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Default point: n=500, d=23, p=4, h=2 (in every panel).
PANELS = [
    {
        "x": "n", "title": "Vary n (d=23, p=4, h=2)",
        "values": [250, 400, 500, 600, 650],
        "model": [3.14, 3.31, 3.41, 3.49, 3.53],
        "calc": [10.0, 13.0, 13.25, 16.0, 15.75],
        "mininet": [10.87, 13.29, 14.0, 15.23, 13.51],
        "lp": {250: 3.21, 400: 3.40, 500: 3.52, 600: 3.60, 650: 3.64},
    },
    {
        "x": "d", "title": "Vary d (n=500, p=4, h=2)",
        "values": [23, 30, 40, 50],
        "model": [3.41, 3.29, 3.19, 3.11],
        "calc": [13.25, 11.25, 11.25, 12.0],
        "mininet": [14.0, 13.76, 13.59, 15.4],
        "lp": {23: 3.52, 30: 3.37},
    },
    {
        "x": "p", "title": "Vary p (n=500, d=23, h=2)",
        "values": [1, 4, 8, 23],
        "model": [4.16, 3.41, 3.31, 2.93],
        "calc": [21.5, 13.25, 13.75, 19.5],
        "mininet": [18.9, 14.0, 13.3, 19.0],
        "lp": {1: 4.00, 4: 3.52, 8: 3.40, 23: 3.30},
    },
    {
        "x": "h", "title": "Vary h (n=500, d=23, p=4)",
        "values": [1, 2, 3, 8],
        "model": [3.97, 3.41, 3.37, 3.36],
        "calc": [17.0, 13.25, 12.44, 12.34],
        "mininet": [16.3, 14.0, 13.1, 13.05],
        "lp": {1: 4.31, 2: 3.52, 3: 3.41, 8: 3.37},
    },
]

# Default categorical palette, slots 1-4 in fixed order (dataviz skill).
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "fig11-oversubscription.png"
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
    fig, axes = plt.subplots(1, 4, figsize=(14, 3.9), sharey=True)
    for ax, panel in zip(axes, PANELS):
        x = panel["values"]
        ax.plot(x, panel["mininet"], color=AQUA, lw=2, marker="o", ms=7,
                mec="white", mew=1.5, label="Mininet, plain ECMP (measured)")
        ax.plot(x, panel["calc"], color=ORANGE, lw=2, ls="--", marker="s",
                ms=6, mec="white", mew=1.5, label="Even-split calculation")
        ax.plot(x, panel["model"], color=BLUE, lw=2, marker="^", ms=7,
                mec="white", mew=1.5, label="Model 7.3 (paper)")
        if panel["lp"]:
            ax.plot(list(panel["lp"]), list(panel["lp"].values()), ls="none",
                    marker="D", ms=8, color=YELLOW, mec=TEXT, mew=1,
                    label="LP (optimal split)")
        ax.set_title(panel["title"], fontsize=10)
        ax.set_xlabel(panel["x"])
        if panel["x"] == "p":
            ax.set_xscale("log", base=2)
            ax.set_xticks(x, [str(v) for v in x])
            ax.minorticks_off()
        else:
            ax.set_xticks(x)
        ax.set_ylim(0, 24)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].set_ylabel("Oversubscription ratio (lower is better)")
    handles, labels = [], []
    for ax in axes:
        for h, label in zip(*ax.get_legend_handles_labels()):
            if label not in labels:
                handles.append(h)
                labels.append(label)
    fig.legend(handles, labels, loc="upper center", ncol=4, frameon=False,
               bbox_to_anchor=(0.5, 0.97))
    fig.suptitle(
        "RNG + Spraypoint: plain ECMP is 3.4-5.8x above the LP best case "
        "(Mininet: worst of 3 matchings, 5 s tests)",
        y=1.03, fontsize=11,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
