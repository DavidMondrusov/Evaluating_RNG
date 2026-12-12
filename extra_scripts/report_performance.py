"""Compact, print-size version of the report's performance figure.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/report_performance.py

Draws the four load-sweep panels (matching/hub x 1.3:1/fixed rate) one row
wide, plus one shared legend, into final-report/plots/performance_results/.
Same data and RNG averaging as plot_batch_load_sweep.py.
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from plot_batch_load_sweep import GRID, MUTED, TEXT, load_runs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results" / "performance" / "performance_results"
OUT = ROOT / "final-report" / "plots" / "performance_results"
PANELS = [
    ("report-matching-1p3to1.png",
     "batch-20261208T052955276972Z-experiment-config.96tor-matching-1p3to1"),
    ("report-matching-fixed.png",
     "batch-20261208T203434498942Z-experiment-config.96tor-matching-common-divisor"),
    ("report-hub-1p3to1.png",
     "batch-20261208T182323091285Z-experiment-config.96tor-hub-1p3to1"),
    ("report-hub-fixed.png",
     "batch-20261208T224650518623Z-experiment-config.96tor-hub-common-divisor"),
]
ORDER = ["RNG mean (3)", "Fat tree", "Azure Clos"]
LABELS = {"RNG mean (3)": "RNG (mean of 3 graphs)"}
SIZE = (1.75, 1.4)  # inches, one quarter of the text width


def style():
    plt.rcParams.update({
        "font.size": 7,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": TEXT,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "text.color": TEXT,
    })


def panel(runs, out, ymax):
    fig, ax = plt.subplots(figsize=SIZE)
    for (label, color), rows in sorted(runs, key=lambda r: ORDER.index(r[0][0])):
        x = [100 * float(row["active_fraction"]) for row in rows]
        y = [float(row["packet_loss_percent"]) for row in rows]
        ax.plot(x, y, color=color, lw=1.3, marker="o", ms=3,
                mec="white", mew=0.5)
    ax.set_xlabel("Active ToRs (%)", labelpad=1)
    ax.set_ylabel("Packet loss (%)", labelpad=1)
    ax.set_xlim(0, 102)
    ax.set_xticks(range(0, 101, 20))
    ax.set_ylim(0, ymax)
    ax.tick_params(length=2, pad=1.5)
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.tight_layout(pad=0.2)
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"wrote {out}")


def legend(colors, out):
    fig = plt.figure(figsize=(5.0, 0.2))
    handles = [Line2D([], [], color=colors[name], lw=1.3, marker="o", ms=3,
                      mec="white", mew=0.5, label=LABELS.get(name, name))
               for name in ORDER]
    fig.legend(handles=handles, loc="center", ncol=3, frameon=False,
               handlelength=2, columnspacing=2.5, borderaxespad=0)
    fig.savefig(out, dpi=300, facecolor="white", bbox_inches="tight", pad_inches=0.01)
    plt.close(fig)
    print(f"wrote {out}")


def main():
    style()
    all_runs = [load_runs(DATA / batch) for _, batch in PANELS]
    # Panels of the same traffic share a y-axis so they can be compared.
    ymax = {}
    for (name, _), runs in zip(PANELS, all_runs):
        kind = name.split("-")[1]
        top = max(float(r["packet_loss_percent"]) for _, rows in runs for r in rows)
        ymax[kind] = max(ymax.get(kind, 0), top)
    for (name, _), runs in zip(PANELS, all_runs):
        kind = name.split("-")[1]
        panel(runs, OUT / name, ymax[kind] * 1.08)
    colors = {label: color for (label, color), _ in all_runs[0]}
    legend(colors, OUT / "report-legend.png")


if __name__ == "__main__":
    main()
