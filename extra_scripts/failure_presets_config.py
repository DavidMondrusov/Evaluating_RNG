"""Write the config for the failure experiments on the matched size presets.

The presets in ``static_results/topology-size-presets.json`` give an RNG, a
Clos fat-tree and an Azure Clos with the same number of ToRs and the same
host capacity per ToR. This script writes one run per ToR count, topology,
failure size and failure seed. Every run is a load sweep with a ``failure``
block, so it measures packet loss at each active fraction before and after
the failure (see "Failure modeling" in the README).

    python3 extra_scripts/failure_presets_config.py \\
        --divisors RNG-07=8.79 FAT-07=3.67 AZ-07=1.54 --buffer-packets 1000

writes ``experiment-config.failure-presets.json``: 96 ToRs, 5% and 10% of
the switches failed, five failure seeds, matching traffic, queues of 1,000
packets on every link. Run it and combine the seeds with:

    sudo ~/mininet-env/bin/python run_experiment.py --config experiment-config.failure-presets.json
    sudo python3 summarize_failures.py test-results/batch-<time>-experiment-config.failure-presets

Each fabric is offered the traffic it can carry when nothing has failed: every
flow gets the full host rate divided by the preset's rate divisor. At the full
host rate the RNG is overloaded several times over before any failure.

``--divisors`` sets the rate divisor of a preset. 8.79, 3.67 and 1.54 are
the passing divisors that the oversubscription binary search found for the
three presets with 96 ToRs, with matching traffic and queues of 1,000
packets (``results/presets-2-hosts-per-tor/binary-search``). The RNG's is
the mean of three random graphs. A preset that is not listed gets its
oversubscription ratio from the even-split calculation in
``results/presets-2-hosts-per-tor/theory/topology-size-even-split.json``.
That ratio can be too small: at it, the two Clos fabrics with 96 ToRs lose 8%
of their traffic before any failure. Use the binary search to find a
preset's divisor. ``--full-rate`` offers the full host rate instead.

``--buffer-packets`` sets the queue length of every link. Without it each
topology keeps its own default: 50 packets for the RNG and the fat tree,
1,000 for the Azure Clos. A divisor holds for the queue length it was found
with.

``--presets`` keeps only the named presets. ``--graph-seeds`` builds each RNG
preset on the given random graphs, one run per graph, and adds the graph to
the run's name. The RNG on two more random graphs:

    python3 extra_scripts/failure_presets_config.py \\
        --divisors RNG-07=8.79 --buffer-packets 1000 \\
        --presets RNG-07 --graph-seeds 2 3 \\
        --output experiment-config.failure-presets-rng-graphs.json

``--first-seed`` sets the first failure seed. Five more failure seeds for the
three fabrics, with the RNG on three random graphs:

    python3 extra_scripts/failure_presets_config.py \\
        --divisors RNG-07=8.79 FAT-07=3.67 AZ-07=1.54 --buffer-packets 1000 \\
        --first-seed 6 --graph-seeds 1 2 3 \\
        --output experiment-config.failure-presets-sets-6-to-10.json

Other sizes and failures, for example a small trial:

    python3 extra_scripts/failure_presets_config.py --tors 12 --seeds 1 \\
        --output experiment-config.failure-presets-trial.json
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRESETS = ROOT / "static_results" / "topology-size-presets.json"
EVEN_SPLIT = (
    ROOT / "results" / "presets-2-hosts-per-tor" / "theory"
    / "topology-size-even-split.json"
)

# 16 streams per flow, 5 seconds and per_switch_hash are the settings the
# oversubscription rate search was validated with on these presets. Matching
# traffic needs an even number of active ToRs. With 96 ToRs these fractions
# are 12, 24, 48, 72 and 96 ToRs; with other sizes the sweep rounds them.
LOAD_SWEEP = {
    "name": "Load sweep",
    "duration_seconds": 5,
    "active_fractions": [0.125, 0.25, 0.5, 0.75, 1.0],
    "matrix_repetitions": 1,
    "streams_per_flow": 16,
}
MODE_NAMES = {"node": "switch", "link": "link"}
RNG = "RNG random graph"


def build_runs(
    presets, ratios, tors, mode, fractions, seeds, traffic, buffer_packets=None,
    only=None, graph_seeds=None, first_seed=1,
):
    """Return the runs, ordered so that each failure seed is complete in turn.

    `ratios` maps a preset id to the divisor of its flows' rate, or is None to
    offer the full host rate. `buffer_packets` is the queue length of every
    link, or None to keep each topology's own default. `only` lists the preset
    ids to use, or is None for every preset with one of the ToR counts.
    `graph_seeds` lists the random graphs to build each RNG preset on, or is
    None for the preset's own graph. The failure seeds are `first_seed` and
    the `seeds - 1` numbers after it.
    """
    chosen = [
        preset
        for count in tors
        for preset in presets
        if preset["derived"]["tor_count"] == count
        and (only is None or preset["id"] in only)
    ]
    missing = set(tors) - {preset["derived"]["tor_count"] for preset in chosen}
    if missing:
        raise ValueError(f"No preset has {sorted(missing)} ToRs")
    runs = []
    for seed in range(first_seed, first_seed + seeds):
        for fraction in fractions:
            for preset, graph_seed in (
                (preset, graph_seed)
                for preset in chosen
                for graph_seed in (
                    graph_seeds
                    if graph_seeds and preset["topology"]["name"] == RNG
                    else [None]
                )
            ):
                routing = preset["recommended_routing"]
                sweep = dict(LOAD_SWEEP)
                if ratios is not None:
                    sweep["rate_divisor"] = round(ratios[preset["id"]], 2)
                topology = preset["topology"]
                extra = {}
                if graph_seed is not None:
                    extra["seed"] = graph_seed
                if buffer_packets is not None:
                    extra["buffer_packets"] = buffer_packets
                if extra:
                    topology = {
                        **topology,
                        "parameters": {**topology["parameters"], **extra},
                    }
                graph = "" if graph_seed is None else f"graph{graph_seed}-"
                runs.append(
                    {
                        "name": (
                            f"{preset['id'].lower()}-{graph}"
                            f"{preset['derived']['tor_count']}tor-"
                            f"{MODE_NAMES[mode]}-{fraction * 100:g}pct-seed{seed}"
                        ),
                        "topology": topology,
                        "routing": {
                            "name": routing["name"],
                            "parameters": {
                                **routing.get("parameters", {}),
                                "per_switch_hash": True,
                            },
                        },
                        "traffic": {"name": traffic, "seed": 1},
                        "experiments": [sweep],
                        "failure": {"mode": mode, "fraction": fraction, "seed": seed},
                    }
                )
    return runs


def _divisor(text):
    """Parse one ``--divisors`` entry such as ``RNG-07=10``."""
    name, separator, value = text.partition("=")
    if not separator:
        raise argparse.ArgumentTypeError(f"{text!r} is not written as ID=DIVISOR")
    return name, float(value)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Write the config for the failure experiments on the size presets."
    )
    parser.add_argument("--tors", type=int, nargs="+", default=[96],
                        help="ToR counts of the presets to use (default: 96)")
    parser.add_argument("--mode", choices=sorted(MODE_NAMES), default="node",
                        help="what fails: node (switches) or link (default: node)")
    parser.add_argument("--fractions", type=float, nargs="+", default=[0.05, 0.1],
                        help="share of the switches or links that fails (default: 0.05 0.1)")
    parser.add_argument("--seeds", type=int, default=5,
                        help="number of failure seeds, counted from --first-seed "
                        "(default: 5)")
    parser.add_argument("--first-seed", type=int, default=1,
                        help="first failure seed (default: 1)")
    parser.add_argument("--traffic", default="Matching host pairs",
                        help="traffic pattern (default: Matching host pairs)")
    parser.add_argument("--divisors", type=_divisor, nargs="+", default=[],
                        metavar="ID=DIVISOR",
                        help="rate divisor of a preset, for example RNG-07=10 "
                        "(default: the preset's even-split oversubscription ratio)")
    parser.add_argument("--buffer-packets", type=int,
                        help="queue length of every link, in packets "
                        "(default: each topology's own default)")
    parser.add_argument("--presets", nargs="+", metavar="ID",
                        help="use only these presets, for example RNG-07 "
                        "(default: every preset with one of the ToR counts)")
    parser.add_argument("--graph-seeds", type=int, nargs="+", metavar="SEED",
                        help="random graphs to build each RNG preset on "
                        "(default: the preset's own graph)")
    parser.add_argument("--full-rate", action="store_true",
                        help="offer every flow the full host rate instead of "
                        "the rate the intact fabric can carry")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "experiment-config.failure-presets.json")
    args = parser.parse_args(argv)

    presets = json.loads(PRESETS.read_text(encoding="utf-8"))["presets"]
    divisors = dict(args.divisors)
    unknown = sorted(set(divisors) - {preset["id"] for preset in presets})
    if unknown:
        parser.error(f"--divisors: no preset is named {', '.join(unknown)}")
    if args.full_rate and divisors:
        parser.error("--divisors cannot be used with --full-rate")
    ratios = None
    if not args.full_rate:
        even_split = json.loads(EVEN_SPLIT.read_text(encoding="utf-8"))["matchings"]
        ratios = {
            name: max(1.0, entry["ecmp_even_split_worst"])
            for name, entry in even_split.items()
        }
        ratios.update(divisors)
    if args.presets:
        unknown = sorted(set(args.presets) - {preset["id"] for preset in presets})
        if unknown:
            parser.error(f"--presets: no preset is named {', '.join(unknown)}")
    runs = build_runs(
        presets, ratios, args.tors, args.mode, args.fractions, args.seeds,
        args.traffic, args.buffer_packets, args.presets, args.graph_seeds,
        args.first_seed,
    )
    args.output.write_text(json.dumps({"runs": runs}, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(runs)} runs to {args.output}")


if __name__ == "__main__":
    main()
