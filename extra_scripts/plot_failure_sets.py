"""Table and figures of a failure experiment with several RNG graphs.

Reads ``runs/<run>/results.json`` and ``runs/<run>/failure-summary.csv`` of
every run in a failure results folder and writes into that folder:

- ``failure-runs.csv``: one row per run with the failed switches by tier,
  the live ToRs that lost every uplink, and the packet loss before and after
  the failure at each share of active ToRs,
- ``failure-<percent>pct-packet-loss-by-active-fraction.png`` and ``.pdf``:
  for each failure size, packet loss against the share of active ToRs, one
  line per fabric. Solid lines are the mean after the failure, dashed lines
  the mean of the same runs before it. The RNG line is the mean over its
  graphs,
- ``failure-packet-loss-by-failure-set.png`` and ``.pdf``: one point per run
  with all ToRs active, and the mean of each fabric and failure size.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_failure_sets.py

uses ``results/presets-2-hosts-per-tor/failures-10-sets``. Give another
folder as the first argument. The runs must be named as
``extra_scripts/failure_presets_config.py`` names them with ``--graph-seeds``.

The figures are drawn at the width of one column of the report (3.35 in),
so their text is 8 pt in print. The colors are those of
``extra_scripts/plot_batch_load_sweep.py``.
"""

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FOLDER = ROOT / "results" / "presets-2-hosts-per-tor" / "failures-10-sets"
FABRICS = {
    "az": ("Azure Clos", "#257de0"),
    "fat": ("Fat tree", "#f47230"),
    "rng": ("RNG", "#00a878"),
}
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
RUN_NAME = re.compile(
    r"(\d+)-(rng|fat|az)-\d+-(?:graph(\d+)-)?\d+tor-switch-([\d.]+)pct-seed(\d+)"
)
# The tiers of the fat tree and the Azure Clos. Every RNG switch is a ToR.
TIERS = {"edge": "tor", "aggregation": "aggregation", "core": "spine"}
MARKERS = {"other": ("o", 14), "cut": ("D", 16), "spine": ("s", 16)}
STEP, GROUP = 1.3, 4.5  # distance between fabrics and between failure sizes


def read_runs(folder):
    """Return one dictionary per run, in the order of the run numbers."""
    runs = []
    for path in sorted(Path(folder).glob("runs/*/results.json")):
        number, fabric, graph, percent, seed = RUN_NAME.fullmatch(
            path.parent.name
        ).groups()
        result = json.loads(path.read_text(encoding="utf-8"))
        nodes = result["topology"]["nodes"]
        # failures.mininet_names numbers the sorted node ids of each type.
        names = {}
        for kind, prefix in (("host", "h"), ("switch", "s")):
            ids = sorted(n["id"] for n in nodes if n["attributes"]["type"] == kind)
            names.update({node: f"{prefix}{i}" for i, node in enumerate(ids, 1)})
        tier = {
            names[n["id"]]: TIERS.get(n["attributes"].get("layer"), "tor")
            for n in nodes
            if n["attributes"]["type"] == "switch"
        }
        neighbours = {}
        for edge in result["topology"]["edges"]:
            a, b = names[edge["source"]], names[edge["target"]]
            neighbours.setdefault(a, set()).add(b)
            neighbours.setdefault(b, set()).add(a)
        failed = set(result["failure"]["failed_switches"])
        failed_tiers = Counter(tier[switch] for switch in failed)
        # A live ToR whose switch neighbours all failed is cut off. In the
        # RNG the neighbours of a ToR are other ToRs.
        cut_off = 0
        for switch, others in neighbours.items():
            if switch in failed or not any(o.startswith("h") for o in others):
                continue
            uplinks = [o for o in others if o.startswith("s")]
            if all(o in failed for o in uplinks):
                cut_off += 1
        loss = {"intact": {}, "rerouted": {}}
        flows = {}
        with open(path.parent / "failure-summary.csv", newline="",
                  encoding="utf-8") as csv_file:
            for row in csv.DictReader(csv_file):
                fraction = float(row["active_fraction"])
                loss[row["phase"]][fraction] = float(row["packet_loss_percent"])
                if row["phase"] == "rerouted":
                    flows[fraction] = (
                        int(row["flow_count"]), int(row["failed_flow_count"])
                    )
        runs.append({
            "run": path.parent.name, "number": int(number), "fabric": fabric,
            "graph": graph or "", "percent": float(percent), "seed": int(seed),
            "failed": failed_tiers, "cut_off": cut_off, "flows": flows,
            "before": loss["intact"], "after": loss["rerouted"],
        })
    if not runs:
        raise SystemExit(f"{folder}: no runs found in runs/")
    return sorted(runs, key=lambda run: run["number"])


def write_table(runs, fractions, out):
    """Write the per-run table."""
    header = [
        "run", "fabric", "rng_graph", "failure_percent", "failure_seed",
        "failed_tors", "failed_aggregation", "failed_spines",
        "live_tors_cut_off", "flows_all_tors_active",
        "failed_flows_all_tors_active",
    ]
    for phase in ("before", "after"):
        header += [f"loss_{phase}_{100 * f:g}pct_active" for f in fractions]
    with open(out, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(header)
        for run in runs:
            flows, failed_flows = run["flows"][1.0]
            writer.writerow(
                [
                    run["run"], run["fabric"], run["graph"],
                    f"{run['percent']:g}", run["seed"],
                    run["failed"]["tor"], run["failed"]["aggregation"],
                    run["failed"]["spine"], run["cut_off"], flows,
                    failed_flows,
                ]
                + [f"{run[phase][f]:.4f}" for phase in ("before", "after")
                   for f in fractions]
            )
    print(f"wrote {out}")


def mean(values):
    values = list(values)
    return sum(values) / len(values)


def style(ax):
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def save(fig, folder, name):
    for suffix in ("png", "pdf"):
        fig.savefig(folder / f"{name}.{suffix}", dpi=300, facecolor="white")
    plt.close(fig)
    print(f"wrote {folder / name}.png and .pdf")


def plot_by_active_fraction(runs, percent, fractions, top, graphs, folder):
    fig, ax = plt.subplots(figsize=(3.35, 2.45))
    x = [100 * f for f in fractions]
    for fabric, (label, color) in FABRICS.items():
        chosen = [
            r for r in runs if r["fabric"] == fabric and r["percent"] == percent
        ]
        if not chosen:
            continue
        before = [mean(r["before"][f] for r in chosen) for f in fractions]
        after = [mean(r["after"][f] for r in chosen) for f in fractions]
        if fabric == "rng" and graphs > 1:
            label = f"{label} mean ({graphs})"
        ax.plot(x, before, color=color, lw=0.9, ls=(0, (3, 2)))
        ax.plot(x, after, color=color, lw=1.6, marker="o", ms=4.5,
                mec="white", mew=0.8, label=label)
        ax.annotate(f"{after[-1]:.1f}%", (x[-1], after[-1]), xytext=(5, 0),
                    textcoords="offset points", va="center", color=TEXT)
    handles, labels = ax.get_legend_handles_labels()
    handles.append(Line2D([], [], color=MUTED, lw=0.9, ls=(0, (3, 2))))
    labels.append("Before the failure")
    ax.legend(handles, labels, loc="upper left", frameon=False,
              handlelength=1.8, borderaxespad=0.1, labelspacing=0.3)
    ax.set_xlabel("Active fraction (%)")
    ax.set_ylabel("Packet loss (%)")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{value:g}" for value in x])
    ax.set_xlim(5, 118)
    ax.set_ylim(-0.4, top)
    style(ax)
    fig.tight_layout(pad=0.3)
    save(fig, folder, f"failure-{percent:g}pct-packet-loss-by-active-fraction")


def kind(run):
    """Return what decides the marker of a run."""
    if run["cut_off"]:
        return "cut"
    if run["fabric"] == "fat" and run["failed"]["spine"]:
        return "spine"
    return "other"


def plot_by_failure_set(runs, percents, folder):
    fig, ax = plt.subplots(figsize=(3.35, 2.75))
    top = max(run["after"][1.0] for run in runs) * 1.06
    ticks, tick_labels = [], []
    for group, percent in enumerate(percents):
        for index, (fabric, (label, color)) in enumerate(FABRICS.items()):
            chosen = sorted(
                (r for r in runs
                 if r["fabric"] == fabric and r["percent"] == percent),
                key=lambda r: r["after"][1.0],
            )
            if not chosen:
                continue
            center = group * GROUP + index * STEP
            # A fixed spread, so that the figure is the same on every run.
            for position, run in enumerate(chosen):
                spread = max(len(chosen) - 1, 1)
                offset = ((position * 7) % len(chosen)) / spread - 0.5
                marker, size = MARKERS[kind(run)]
                ax.scatter(center + 0.5 * offset, run["after"][1.0], s=size,
                           marker=marker, color=color, edgecolor="white",
                           linewidth=0.4, zorder=3)
            average = mean(r["after"][1.0] for r in chosen)
            ax.hlines(average, center - 0.36, center + 0.36, color=TEXT,
                      lw=1.2, zorder=4)
            ax.annotate(f"{average:.1f}", (center + 0.36, average),
                        xytext=(2, 0), textcoords="offset points",
                        va="center", fontsize=7, color=TEXT, zorder=5)
            ticks.append(center)
            tick_labels.append(label.replace(" ", "\n"))
        ax.text(group * GROUP + STEP, top, f"{percent:g}% of switches failed",
                ha="center", va="bottom", fontsize=7.5, color=TEXT)
        if group:
            ax.axvline(group * GROUP - 0.62, color=GRID, lw=0.8)
    ax.set_xticks(ticks)
    ax.set_xticklabels(tick_labels)
    ax.tick_params(axis="x", length=0)
    ax.set_xlim(-0.6, (len(percents) - 1) * GROUP + 2 * STEP + 0.95)
    ax.set_ylim(-1, top)
    ax.set_ylabel("Packet loss, all ToRs active (%)")
    style(ax)
    ax.legend(
        [
            Line2D([], [], color=TEXT, lw=1.2),
            Line2D([], [], color=MUTED, marker="s", ls="", ms=4.5),
            Line2D([], [], color=MUTED, marker="D", ls="", ms=4.5),
            Line2D([], [], color=MUTED, marker="o", ls="", ms=4.5),
        ],
        ["Mean", "Fat tree spine failed", "Pod cut off", "Other runs"],
        loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2, frameon=False,
        handlelength=1.4, columnspacing=1.2, labelspacing=0.3,
    )
    fig.tight_layout(pad=0.3)
    save(fig, folder, "failure-packet-loss-by-failure-set")


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FOLDER
    runs = read_runs(folder)
    fractions = sorted(runs[0]["after"])
    percents = sorted({run["percent"] for run in runs})
    graphs = len({run["graph"] for run in runs if run["fabric"] == "rng"})
    write_table(runs, fractions, folder / "failure-runs.csv")
    plt.rcParams.update({
        "font.size": 8, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
        "axes.linewidth": 0.6, "xtick.major.width": 0.6,
        "ytick.major.width": 0.6, "pdf.fonttype": 42,
    })
    # One packet loss axis for all failure sizes, from the highest mean.
    top = 1.18 * max(
        mean(r["after"][f] for r in runs
             if r["fabric"] == fabric and r["percent"] == percent)
        for fabric in FABRICS for percent in percents for f in fractions
        if any(r["fabric"] == fabric and r["percent"] == percent for r in runs)
    )
    for percent in percents:
        plot_by_active_fraction(runs, percent, fractions, top, graphs, folder)
    plot_by_failure_set(runs, percents, folder)


if __name__ == "__main__":
    main()
