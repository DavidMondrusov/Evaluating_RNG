"""Figure 11 across topologies: theory (even split) vs real traffic (Mininet).

Theory = worst of 3 matchings, every switch splitting traffic evenly over its
own routing's next hops (RNG: Spraypoint p=4 h=2, Clos: ECMP shortest path),
read from results/presets-4-hosts-per-tor/theory/topology-size-even-split.json.
Real = Mininet rate search (ECMP / Spraypoint with per_switch_hash, 16
streams per flow, 95% delivery), worst of the same 3 matchings:
    fat tree  test-results/batch-20261204T202256117224Z-...fattree-presets-rate-search
    Azure     test-results/batch-20261204T205606379489Z-...azure-presets-rate-search
    limit     test-results/batch-20261205T000249596686Z-...limit-test-rate-search
              (AZ-09..11) and batch-20261205T045232250598Z-...gate-rerun
              (AZ-12, FAT-06, FAT-07; AZ-13..15 are past the ~1k host limit)
    RNG       Figure 11 n panel (d=23, p=4, h=2, 1 host per ToR, ToR 1:1);
              its theory values come from extra_scripts/even_split_ratio.py
              (the RNG presets use 4 hosts per ToR, so they are not plotted).
    reruns    batch-20261205T184831964808Z-...gate-rerun-late-small: RNG n600,
              n650 and FAT-05 again after the start-gate fix (they started late).

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_topology_sizes.py \
        docs/fig11-topologies.png
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"

# 4-hosts-per-ToR presets (David's original sizes), even-split theory.
THEORY_4_HOSTS = "results/presets-4-hosts-per-tor/theory/topology-size-even-split.json"

# Mininet rate search, worst of 3 matchings (ToRs -> ratio).
REAL = {
    "FAT": {12: 2.37, 24: 3.17, 36: 3.24, 48: 3.46, 60: 3.27, 72: 2.84,
            96: 3.09},
    "AZ": {12: 2.55, 24: 2.91, 36: 2.67, 48: 2.27, 60: 2.67,
           72: 2.56, 96: 2.31, 120: 2.40, 144: 2.58, 180: 2.33, 216: 2.46,
           264: 2.24},
}
# RNG presets at 4 hosts per ToR (RNG-01..12), Mininet rate search:
#   test-results/batch-20261206T213228249963Z-...rng-presets-rate-search
REAL_RNG_4HOSTS = {12: 6.20, 24: 7.55, 36: 7.91, 48: 6.11, 60: 5.97, 72: 6.10,
                   96: 6.98, 120: 6.75, 144: 6.94, 180: 7.40, 216: 8.00,
                   264: 8.63}
# RNG Figure 11 n panel: ToRs -> (theory even split, real).
RNG_FIG11 = {250: (10.00, 10.89), 400: (13.00, 11.42), 500: (13.25, 11.89),
             600: (16.00, 13.42), 650: (15.75, 15.82)}

FAMILIES = (  # prefix, label, color, marker
    ("RNG", "RNG + Spraypoint", ORANGE, "s"),
    ("FAT", "Fat tree + ECMP", BLUE, "o"),
    ("AZ", "Azure Clos + ECMP", AQUA, "^"),
)


def theory():
    rows = json.load(open(ROOT / THEORY_4_HOSTS))
    out = {prefix: {} for prefix, *_ in FAMILIES}
    for preset, row in rows["matchings"].items():
        prefix = preset.split("-")[0]
        tors = row["parameters"].get("n") or row["parameters"].get("tors")
        if tors is None:  # Azure: podsets * pods * tors per pod
            p = row["parameters"]
            tors = p["podsets"] * p["pods_per_podset"] * p["tors_per_pod"]
        out[prefix][tors] = row["ecmp_even_split_worst"]
    return out


def style(ax):
    ax.grid(color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "docs/fig11-topologies.png"
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
    th = theory()
    fig, (left, right) = plt.subplots(1, 2, figsize=(12, 4.4),
                                      gridspec_kw={"width_ratios": [1.6, 1]})

    # RNG dots come from the Fig 11 runs (1 host per ToR), not from the RNG
    # presets (4 hosts per ToR), so its theory line must be the same setup.
    th["RNG"] = {n: t for n, (t, _) in RNG_FIG11.items()}
    for prefix, label, color, marker in FAMILIES:
        xs = sorted(th[prefix])
        left.plot(xs, [th[prefix][x] for x in xs], color=color, lw=2,
                  label=f"{label}: theory")
        real = REAL.get(prefix) or {n: r for n, (_, r) in RNG_FIG11.items()}
        rx = sorted(real)
        left.plot(rx, [real[x] for x in rx], ls="none", marker=marker, ms=8,
                  color=color, mec="white", mew=1.5,
                  label=f"{label}: real traffic")
        # Right panel: theory vs real for the same topology.
        if prefix == "RNG":
            pairs = list(RNG_FIG11.values())
        else:
            pairs = [(th[prefix][n], r) for n, r in real.items()]
        right.plot([t for t, _ in pairs], [r for _, r in pairs], ls="none",
                   marker=marker, ms=8, color=color, mec="white", mew=1.5,
                   label=label)

    left.set_xlabel("ToR switches")
    left.set_ylabel("Oversubscription ratio (lower is better)")
    left.set_xlim(0, 670)
    left.set_ylim(0, 20)
    left.set_title("Ratio vs size (lines: theory, dots: Mininet)", fontsize=10)
    left.legend(frameon=False, fontsize=8.5, ncol=1, loc="upper left")
    style(left)

    lim = 17
    right.plot([0, lim], [0, lim], color=MUTED, lw=1, ls="--")
    right.text(lim - 3.2, lim - 1.2, "real = theory", ha="right",
               color=MUTED, fontsize=8.5)
    right.set_xlim(0, lim)
    right.set_ylim(0, lim)
    right.set_aspect("equal")
    right.set_xlabel("Theory (even split)")
    right.set_ylabel("Real traffic (Mininet)")
    right.set_title("Each dot is one topology size", fontsize=10)
    right.legend(frameon=False, fontsize=8.5, loc="upper left")
    style(right)

    fig.suptitle("Figure 11 across topologies: worst-case matching, "
                 "each topology with its own routing", fontsize=11)
    fig.tight_layout()
    fig.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
