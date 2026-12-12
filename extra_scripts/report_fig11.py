"""Compact, print-size version of the report's Figure 1 (RNG oversubscription
ratio as n, d, p and h vary). Same numbers as plot_fig11.py at commit a446bd1
(with n=800 and n=1000); see that script for the result folders.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/report_fig11.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = (Path(__file__).resolve().parents[1] / "final-report" / "plots"
       / "oversubscription_results" / "report-fig11.png")

# Default point: n=500, d=23, p=4, h=2 (in every panel).
PANELS = [
    {
        "x": "n", "title": "Vary n (d=23, p=4, h=2)",
        "values": [250, 400, 500, 600, 650, 800, 1000],
        "model": [3.14, 3.31, 3.41, 3.49, 3.53, 3.66, 3.83],
        "calc": [10.0, 13.0, 13.25, 16.0, 15.75, 17.75, 27.87],
        "mininet": [10.89, 11.42, 11.89, 13.42, 15.82, 18.53, 22.35],
        "lp": {250: 3.21, 400: 3.40, 500: 3.52, 600: 3.60, 650: 3.64},
    },
    {
        "x": "d", "title": "Vary d (n=500, p=4, h=2)",
        "values": [23, 30, 40, 50],
        "model": [3.41, 3.29, 3.19, 3.11],
        "calc": [13.25, 11.25, 11.25, 12.0],
        "mininet": [11.89, 11.24, 13.17, 13.72],
        "lp": {23: 3.52, 30: 3.37, 40: 3.23, 50: 3.14},
    },
    {
        "x": "p", "title": "Vary p (n=500, d=23, h=2)",
        "values": [1, 4, 8, 23],
        "model": [4.16, 3.41, 3.31, 2.93],
        "calc": [21.5, 13.25, 13.75, 19.5],
        "mininet": [17.26, 11.89, 12.06, 16.09],
        "lp": {1: 4.00, 4: 3.52, 8: 3.40, 23: 3.30},
    },
    {
        "x": "h", "title": "Vary h (n=500, d=23, p=4)",
        "values": [1, 2, 3, 8],
        "model": [3.97, 3.41, 3.37, 3.36],
        "calc": [17.0, 13.25, 12.44, 12.34],
        "mininet": [13.72, 11.89, 11.86, 12.37],
        "lp": {1: 4.31, 2: 3.52, 3: 3.41, 8: 3.37},
    },
]

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def main():
    plt.rcParams.update({
        "font.size": 7, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
    fig, axes = plt.subplots(1, 4, figsize=(7.0, 1.75), sharey=True)
    for ax, panel in zip(axes, PANELS):
        x = panel["values"]
        ax.plot(x, panel["mininet"], color=AQUA, lw=1.3, marker="o", ms=3.5,
                mec="white", mew=0.6, label="Mininet, ECMP (measured)")
        ax.plot(x, panel["calc"], color=ORANGE, lw=1.3, ls="--", marker="s",
                ms=3, mec="white", mew=0.6, label="Even-split calculation")
        ax.plot(x, panel["model"], color=BLUE, lw=1.3, marker="^", ms=3.5,
                mec="white", mew=0.6, label="Model 7.3 (paper)")
        ax.plot(list(panel["lp"]), list(panel["lp"].values()), ls="none",
                marker="D", ms=3.5, color=YELLOW, mec=TEXT, mew=0.5,
                label="LP (optimal split)")
        ax.set_title(panel["title"], fontsize=7, pad=3)
        ax.set_xlabel(panel["x"], labelpad=1)
        if panel["x"] == "p":
            ax.set_xscale("log", base=2)
            ax.set_xticks(x, [str(v) for v in x])
            ax.minorticks_off()
        elif panel["x"] == "n":
            ax.set_xticks([250, 500, 800, 1000])
        else:
            ax.set_xticks(x)
        ax.set_ylim(0, 30)
        ax.tick_params(length=2, pad=1.5)
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].set_ylabel("Oversubscription ratio", labelpad=1)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=4, frameon=False,
               bbox_to_anchor=(0.5, 1.0), handlelength=2.2, columnspacing=2.5)
    fig.tight_layout(pad=0.2, rect=(0, 0, 1, 0.88), w_pad=0.8)
    fig.savefig(OUT, dpi=300, facecolor="white")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
