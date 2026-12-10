"""Plot packet loss by active fraction for each topology in a batch.

    ~/rng-oversubscription/plot-env/bin/python \
        extra_scripts/plot_batch_load_sweep.py \
        test-results/batch-20261208T052955276972Z-experiment-config.96tor-matching-1p3to1

Writes packet-loss-by-active-fraction.png into the batch folder. The RNG line
is the arithmetic mean of the three RNG runs at each active fraction.
"""

import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FOLDER = (
    ROOT
    / "test-results"
    / "batch-20261208T052955276972Z-experiment-config.96tor-matching-1p3to1"
)
TOPOLOGIES = {
    "01-az-": ("Azure Clos", "#257de0"),
    "01-fat-": ("Fat tree", "#f47230"),
    "02-fat-": ("Fat tree", "#f47230"),
    "02-rng-": ("RNG 1", "#00a878"),
    "03-rng-": ("RNG 1", "#00a878"),
    "04-rng-": ("RNG 2", "#00a878"),
    "05-rng-": ("RNG 3", "#00a878"),
}
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def load_runs(folder):
    runs = []
    for run_dir in sorted(Path(folder).iterdir()):
        csv_path = run_dir / "load-sweep.csv"
        if not csv_path.is_file():
            continue
        topology = next(
            (value for prefix, value in TOPOLOGIES.items()
             if run_dir.name.startswith(prefix)),
            None,
        )
        if topology is None:
            raise SystemExit(f"Unrecognized topology directory: {run_dir.name}")
        with csv_path.open(newline="", encoding="utf-8") as csv_file:
            rows = list(csv.DictReader(csv_file))
        if not rows:
            raise SystemExit(f"No load-sweep rows in {csv_path}")
        runs.append((topology, rows))
    if not runs:
        raise SystemExit(f"No topology load-sweep CSVs found in {folder}")
    rng_runs = [(topology, rows) for topology, rows in runs
                if topology[0].startswith("RNG ")]
    if len(rng_runs) != 3:
        raise SystemExit(f"Expected three RNG runs, found {len(rng_runs)}")
    fraction_sets = [
        {float(row["active_fraction"]) for row in rows}
        for _, rows in rng_runs
    ]
    if any(fractions != fraction_sets[0] for fractions in fraction_sets[1:]):
        raise SystemExit("The three RNG runs have different active fractions")
    rng_rows = []
    for fraction in sorted(fraction_sets[0]):
        samples = [
            next(row for row in rows
                 if float(row["active_fraction"]) == fraction)
            for _, rows in rng_runs
        ]
        rng_rows.append({
            "active_fraction": str(fraction),
            "packet_loss_percent": str(sum(
                float(row["packet_loss_percent"]) for row in samples
            ) / len(samples)),
        })
    return (
        [(topology, rows) for topology, rows in runs
         if not topology[0].startswith("RNG ")]
        + [( ("RNG mean (3)", "#00a878"), rng_rows)]
    )


def plot_packet_loss(output_folder, runs):
    plt.rcParams.update({
        "font.size": 10,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": TEXT,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "text.color": TEXT,
    })
    fig, ax = plt.subplots(figsize=(9, 5.2))
    for (label, color), rows in runs:
        x = [100 * float(row["active_fraction"]) for row in rows]
        y = [float(row["packet_loss_percent"]) for row in rows]
        ax.plot(x, y, color=color, lw=2, marker="o", ms=6,
                mec="white", mew=1.2, label=label)
    ax.set_title("Packet loss by active fraction", fontsize=11)
    ax.set_xlabel("Active fraction (%)")
    ax.set_ylabel("Packet loss (%)")
    ax.set_xlim(0, 100)
    ax.set_xticks(range(0, 101, 10))
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(loc="best", frameon=False)
    fig.tight_layout()
    output = Path(output_folder) / "packet-loss-by-active-fraction.png"
    fig.savefig(output, dpi=160, facecolor="white")
    plt.close(fig)
    print(f"wrote {output}")


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER
    output_folder = Path(sys.argv[2]) if len(sys.argv) > 2 else folder
    output_folder.mkdir(parents=True, exist_ok=True)
    runs = load_runs(folder)
    plot_packet_loss(output_folder, runs)


if __name__ == "__main__":
    main()