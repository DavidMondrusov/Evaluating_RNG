"""One chart per topology: theory (even split) vs real traffic (Mininet).

Same data as plot_topology_sizes.py (REAL, RNG_FIG11, theory()). Each topology
gets its own y-scale, so the small fat tree / Azure differences are visible.
Writes docs/fig11-rng.png, docs/fig11-per-topology.png (all three) and the
fat tree / Azure charts into results/presets-4-hosts-per-tor/.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_topology_panels.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_topology_sizes import (  # noqa: E402
    FAMILIES, GRID, MUTED, REAL, RNG_FIG11, ROOT, TEXT, style, theory,
)

PRESETS_DIR = "results/presets-4-hosts-per-tor"
FILES = {  # where each single-topology chart goes
    "RNG": "docs/fig11-rng.png",
    "FAT": f"{PRESETS_DIR}/fig11-fattree.png",
    "AZ": f"{PRESETS_DIR}/fig11-azure.png",
}
NOTES = {
    "RNG": "Figure 11 runs: d=23, Spraypoint p=4 h=2, 1 host per ToR",
    "FAT": "Presets: hosts per ToR = radix/2, ECMP",
    "AZ": "Presets: 4 hosts per ToR, ECMP",
}


def series(prefix, th):
    if prefix == "RNG":
        th_line = {n: t for n, (t, _) in RNG_FIG11.items()}
        real = {n: r for n, (_, r) in RNG_FIG11.items()}
    else:
        real = REAL[prefix]
        # Theory over the measured range only, so both cover the same sizes.
        th_line = {n: t for n, t in th[prefix].items() if n <= max(real)}
    return th_line, real


def draw(ax, prefix, label, color, marker, th):
    th_line, real = series(prefix, th)
    xs = sorted(th_line)
    ax.plot(xs, [th_line[x] for x in xs], color=color, lw=2, label="Theory (even split)")
    rx = sorted(real)
    ax.plot(rx, [real[x] for x in rx], ls="none", marker=marker, ms=8,
            color=color, mec="white", mew=1.5, label="Real traffic (Mininet)")
    for x in rx:  # label each measured point with real/theory
        if x in th_line:
            ax.annotate(f"{real[x] / th_line[x]:.2f}×", (x, real[x]),
                        textcoords="offset points", xytext=(0, 9),
                        ha="center", fontsize=7.5, color=MUTED)
    top = max(max(real.values()), max(th_line.values()))
    ax.set_ylim(0, top * 1.25)
    ax.set_xlim(0, max(xs + rx) * 1.06)
    ax.set_xlabel("ToR switches")
    ax.set_ylabel("Oversubscription ratio (lower is better)")
    ax.set_title(f"{label}\n{NOTES[prefix]}", fontsize=10)
    ax.legend(frameon=False, fontsize=8.5, loc="lower right")
    style(ax)


def main():
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
    th = theory()
    note = "Labels: real / theory. Worst of 3 matchings per size."
    for prefix, label, color, marker in FAMILIES:
        fig, ax = plt.subplots(figsize=(6.4, 4.2))
        draw(ax, prefix, label, color, marker, th)
        fig.text(0.01, 0.0, note, fontsize=7.5, color=MUTED)
        fig.tight_layout()
        out = ROOT / FILES[prefix]
        fig.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        print(f"wrote {out.relative_to(ROOT)}")

    fig, axes = plt.subplots(1, 3, figsize=(16, 4.6))
    for ax, family in zip(axes, FAMILIES):
        draw(ax, *family, th)
    fig.suptitle("Figure 11 per topology: theory vs real traffic", fontsize=11)
    fig.text(0.01, 0.0, note, fontsize=7.5, color=MUTED)
    fig.tight_layout()
    out = ROOT / "docs/fig11-per-topology.png"
    fig.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
