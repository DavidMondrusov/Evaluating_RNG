"""Summary table and charts for results/presets-2-hosts-per-tor/.

Reads the copied Mininet runs (mininet/<ID>/rate-search.csv) and the
even-split theory (theory/topology-size-even-split.json), and writes into
that folder:
  summary.csv            one row per preset: theory, real, validity notes
  fig11-all-2hosts.png   the three topologies on one chart
  fig11-rng.png, fig11-fattree.png, fig11-azure.png   one per topology

Real = worst of the 3 matchings of 1 / (best worst-flow rate as a fraction
of the host link), the same estimate as the 4-host folder.

    ~/rng-oversubscription/plot-env/bin/python extra_scripts/report_presets_2hosts.py

With --report <file.png>, also draws the all-families chart sized for one
column of the two-column report (no title; the caption replaces it).
"""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_topology_sizes import FAMILIES, MUTED, ROOT, TEXT, style  # noqa: E402

FOLDER = ROOT / "results/presets-2-hosts-per-tor"
FILES = {"RNG": "fig11-rng.png", "FAT": "fig11-fattree.png", "AZ": "fig11-azure.png"}
NOTES = {
    "RNG": "2 hosts per ToR, Spraypoint (preset p, h)",
    "FAT": "2 hosts per ToR (fixed-host mode), ECMP",
    "AZ": "2 hosts per ToR, ECMP",
}
DIP = 0.05  # worst-flow delivery drop at a lighter load that counts as a dip
# Runs where the VM, not the network, set the result: at the rate that set
# it (4.8-7.2 Gbit/s in total) many iperf clients sent less than asked. The
# measured ratio is an upper bound; counting only what was sent gives the
# lower value in brackets (optimistic: less sent also means less load).
VM_LIMITED = {
    "AZ-13": "246 of 720 senders short at 1/1; network-only 1.47",
    "AZ-14": "44 of 864 senders short at 1/1.75; network-only 1.63",
    "AZ-15": "21 of 960 senders short at 1/2; network-only 1.65",
}


def tors_of(row):
    p = row["parameters"]
    if "n" in p or "tors" in p:
        return p.get("n") or p.get("tors")
    return p["podsets"] * p["pods_per_podset"] * p["tors_per_pod"]


def divisor(value):
    return f"1/{value:g}"


def analyse(run_dir):
    best = defaultdict(float)            # seed -> best worst-flow rate
    worst = defaultdict(dict)            # seed -> divisor -> worst fraction
    passed = defaultdict(dict)           # seed -> divisor -> passed
    failed = defaultdict(int)            # divisor -> failed flows
    flows = 0
    with open(run_dir / "rate-search.csv", newline="") as handle:
        for row in csv.DictReader(handle):
            seed, div = row["seed"], float(row["rate_divisor"])
            flows = int(row["flow_count"])
            passed[seed][div] = row["passed"] == "1"
            failed[div] += int(row["failed_flow_count"] or 0)
            if row["worst_pair_fraction"]:  # empty when a flow never started
                fraction = float(row["worst_pair_fraction"])
                best[seed] = max(best[seed], fraction / div)
                worst[seed][div] = fraction
    first_pass = {
        seed: min((d for d, ok in by.items() if ok), default=None)
        for seed, by in passed.items()
    }
    pass_then_fail = any(
        first is not None and any(not ok for d, ok in passed[s].items() if d > first)
        for s, first in first_pass.items()
    )
    dips = sum(
        1 for by in worst.values()
        for a, b in zip(sorted(by), sorted(by)[1:]) if by[b] < by[a] - DIP
    )
    return {
        "real": max(1 / rate for rate in best.values()),
        "first_pass": [first_pass[s] for s in sorted(first_pass)],
        "failed": {d: n for d, n in sorted(failed.items()) if n},
        "pass_then_fail": pass_then_fail,
        "dips": dips,
        "flows": flows,
    }


def status(result):
    notes = []
    if result["failed"]:
        total = sum(result["failed"].values())
        where = ", ".join(divisor(d) for d in result["failed"])
        notes.append(f"{total} failed flow{'s' if total != 1 else ''} at {where}")
    if result["dips"]:
        notes.append(f"{result['dips']} small dip{'s' if result['dips'] != 1 else ''} "
                     "under overload")
    if result["pass_then_fail"]:
        return "CHECK (passed, then failed at a lighter load)"
    return "valid" + (f" ({'; '.join(notes)})" if notes else "")


def main():
    theory = json.loads(
        (FOLDER / "theory/topology-size-even-split.json").read_text()
    )["matchings"]
    rows = []
    for preset, th in theory.items():
        run_dir = FOLDER / "mininet" / preset
        if not run_dir.exists():
            continue
        result = analyse(run_dir)
        tors = tors_of(th)
        rows.append({
            "preset": preset, "tors": tors, "hosts": result["flows"],
            "hosts_per_tor": result["flows"] // tors,
            "theory_even_split": round(th["ecmp_even_split_worst"], 2),
            "real_mininet": round(result["real"], 2),
            "real_over_theory": round(result["real"] / th["ecmp_even_split_worst"], 2),
            "all_flows_pass_at": " ".join(divisor(d) for d in result["first_pass"]),
            "status": (
                f"upper bound: VM limit ({VM_LIMITED[preset]})" if preset in VM_LIMITED
                else status(result)
            ),
        })
    order = {prefix: i for i, (prefix, *_) in enumerate(FAMILIES)}
    rows.sort(key=lambda r: (order[r["preset"].split("-")[0]], r["tors"]))
    with open(FOLDER / "summary.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} rows to summary.csv")

    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
    })
    data = {prefix: [r for r in rows if r["preset"].startswith(prefix + "-")]
            for prefix, *_ in FAMILIES}

    def plot(ax, prefix, label, color, marker, prefix_label=False):
        family = data[prefix]
        xs = [r["tors"] for r in family]
        name = f"{label}: " if prefix_label else ""
        ax.plot(xs, [r["theory_even_split"] for r in family], color=color, lw=2,
                label=f"{name}theory (even split)")
        clean = [r for r in family if r["preset"] not in VM_LIMITED]
        ax.plot([r["tors"] for r in clean], [r["real_mininet"] for r in clean],
                ls="none", marker=marker, ms=8, color=color, mec="white",
                mew=1.5, label=f"{name}real traffic (Mininet)")
        limited = [r for r in family if r["preset"] in VM_LIMITED]
        if limited:  # hollow: upper bound, the VM could not send it all
            ax.plot([r["tors"] for r in limited],
                    [r["real_mininet"] for r in limited], ls="none",
                    marker=marker, ms=8, mfc="white", mec=color, mew=1.5,
                    label=f"{name}upper bound (VM limit)")

    for prefix, label, color, marker in FAMILIES:
        fig, ax = plt.subplots(figsize=(6.4, 4.2))
        plot(ax, prefix, label, color, marker)
        last = -1e9
        for r in data[prefix]:  # skip labels that would collide
            if r["tors"] - last < 30:
                continue
            last = r["tors"]
            ax.annotate(f"{r['real_over_theory']:.2f}×", (r["tors"], r["real_mininet"]),
                        textcoords="offset points", xytext=(0, 9), ha="center",
                        fontsize=7, color=MUTED)
        top = max(max(r["real_mininet"], r["theory_even_split"]) for r in data[prefix])
        ax.set_ylim(0, top * 1.25)
        ax.set_xlim(0, 510)
        ax.set_xlabel("ToR switches")
        ax.set_ylabel("Oversubscription ratio")
        ax.set_title(f"{label}\n{NOTES[prefix]}", fontsize=10)
        ax.legend(frameon=False, fontsize=8.5, loc="lower right")
        style(ax)
        fig.text(0.01, 0.0, "Labels: real / theory. Worst of 3 matchings per size.",
                 fontsize=7.5, color=MUTED)
        fig.tight_layout()
        fig.savefig(FOLDER / FILES[prefix], dpi=160, bbox_inches="tight",
                    facecolor="white")
        plt.close(fig)
        print(f"wrote {FILES[prefix]}")

    fig, ax = plt.subplots(figsize=(9, 5.6))
    for family in FAMILIES:
        plot(ax, *family, prefix_label=True)
    ax.set_xlim(0, 510)
    ax.set_ylim(0, 20)
    ax.set_xlabel("ToR switches")
    ax.set_ylabel("Oversubscription ratio")
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="upper center",
              bbox_to_anchor=(0.5, -0.14))
    style(ax)
    ax.set_title("2 hosts per ToR presets: lines theory, dots Mininet\n"
                 "Worst of 3 matchings per size; same ToRs and hosts for all "
                 "three at every size", fontsize=10)
    fig.tight_layout()
    fig.savefig(FOLDER / "fig11-all-2hosts.png", dpi=160, bbox_inches="tight",
                facecolor="white")
    print("wrote fig11-all-2hosts.png")
    plt.close(fig)

    if "--report" in sys.argv:
        report_chart(data, Path(sys.argv[sys.argv.index("--report") + 1]))


def report_chart(data, out):
    """One-column version: drawn at print size, so its text stays readable."""
    plt.rcParams.update({"font.size": 8})
    fig, ax = plt.subplots(figsize=(3.4, 2.0))
    names = {"RNG": "RNG", "FAT": "Fat tree", "AZ": "Azure Clos"}
    for prefix, _, color, marker in FAMILIES:
        family = data[prefix]
        ax.plot([r["tors"] for r in family], [r["theory_even_split"] for r in family],
                color=color, lw=1.5, label=f"{names[prefix]} estimate")
        clean = [r for r in family if r["preset"] not in VM_LIMITED]
        ax.plot([r["tors"] for r in clean], [r["real_mininet"] for r in clean],
                ls="none", marker=marker, ms=6 if marker == "^" else 5, color=color, mec="white", mew=0.8,
                label=f"{names[prefix]} measured")
        limited = [r for r in family if r["preset"] in VM_LIMITED]
        if limited:
            ax.plot([r["tors"] for r in limited], [r["real_mininet"] for r in limited],
                    ls="none", marker=marker, ms=5, mfc="white", mec=color, mew=1,
                    label=f"{names[prefix]} upper bound")
    ax.set_xlim(0, 500)
    ax.set_ylim(0, 19)
    ax.set_xlabel("ToR switches")
    ax.set_ylabel("Oversubscription ratio")
    # Caption says lines are estimates and points are measured, so the
    # legend only names the families (one row).
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=color, lw=1.5, marker=marker,
                      ms=5 if marker != "^" else 6, mec="white", mew=0.8,
                      label=names[prefix])
               for prefix, _, color, marker in FAMILIES]
    az_color, az_marker = [(c, m) for p, _, c, m in FAMILIES if p == "AZ"][0]
    handles.append(Line2D([], [], ls="none", marker=az_marker, ms=5, mfc="white",
                          mec=az_color, mew=1, label="Upper bound"))
    ax.legend(handles=handles, frameon=False, fontsize=7, ncol=4, loc="lower center",
              bbox_to_anchor=(0.45, 1.0), columnspacing=1.0, handlelength=1.8,
              handletextpad=0.4, borderaxespad=0.2)
    style(ax)
    fig.tight_layout()
    fig.savefig(out, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
