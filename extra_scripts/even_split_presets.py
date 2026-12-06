"""Even-split theory for every preset in a topology-size presets file.

The "theory" side of the theory-vs-real comparison: worst of 3 uniform random
ToR matchings (seeds 1-3, the same matchings the rate search uses), every
switch splitting traffic evenly over its own routing's next hops:
  RNG               Spraypoint (preset's recommended p, h)
  Clos / Azure      ECMP shortest path
Same output format as the original static_results/topology-size-even-split.json.

Needs the Mininet venv (imports run_experiment), no root:

    ~/mininet-env/bin/python extra_scripts/even_split_presets.py \
        results/presets-2-hosts-per-tor/theory/topology-size-presets.json \
        results/presets-2-hosts-per-tor/theory/topology-size-even-split.json
"""

import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_experiment as rx  # noqa: E402
from even_split_ratio import even_split_ratio  # noqa: E402
from even_split_topologies import ecmp_even_split_ratio  # noqa: E402
from experiments.oversub_tests import max_concurrent_flow as mcf  # noqa: E402

SEEDS = (1, 2, 3)
METRIC = (
    "maximum link utilization under equal-split routing over three matching "
    "seeds; each topology uses its own routing (RNG: Spraypoint, Clos "
    "fat-tree and Azure Clos: ECMP shortest path)"
)


def spraypoint_ratios(topology, tors, capacity, host_capacity, p, h):
    mcf.load_protocol()
    from spraypoint import SpraypointParams
    from spraypoint.levels import compute_levels

    params = SpraypointParams(**{**mcf.DEFAULT_PARAMETERS, "p": p, "h": h})
    fabric = mcf.fabric_from_topology(topology)
    neighbours = {tor: sorted(fabric.neighbors(tor)) for tor in tors}
    cache = {}

    def next_hops(destination):
        if destination not in cache:
            cache[destination] = compute_levels(
                fabric, destination, params
            ).next_hops
        return cache[destination]

    return [
        even_split_ratio(
            capacity, host_capacity, neighbours, next_hops,
            mcf._matching(tors, "pairs", random.Random(seed)),
        )
        for seed in SEEDS
    ]


def ecmp_ratios(tors, capacity, host_capacity):
    adjacency = defaultdict(list)
    for u, v in capacity:
        adjacency[u].append(v)
    cache = {}
    return [
        ecmp_even_split_ratio(
            capacity, host_capacity, adjacency,
            mcf._matching(tors, "pairs", random.Random(seed)), cache,
        )
        for seed in SEEDS
    ]


def main():
    presets_path, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    presets = json.loads(presets_path.read_text())["presets"]
    matchings = {}
    for preset in presets:
        started = time.time()
        topology_config = preset["topology"]
        # Clos presets list no routing: plain ECMP.
        routing = preset.get("recommended_routing") or {"name": "ECMP shortest path"}
        topology = rx.TOPOLOGIES[topology_config["name"]]["builder"](
            **topology_config["parameters"]
        )
        capacity, host_capacity, _, tors = mcf._fabric(topology)
        if routing["name"] == "Spraypoint":
            ratios = spraypoint_ratios(
                topology, tors, capacity, host_capacity,
                routing["parameters"]["p"], routing["parameters"]["h"],
            )
        else:
            ratios = ecmp_ratios(tors, capacity, host_capacity)
        matchings[preset["id"]] = {
            "topology": topology_config["name"],
            "parameters": topology_config["parameters"],
            "traffic": "uniform random ToR pair matching",
            "matching_seeds": list(SEEDS),
            "ecmp_even_split": ratios,
            "ecmp_even_split_worst": max(ratios),
            "routing": routing,
        }
        print(f"{preset['id']}: {len(tors)} ToRs, worst {max(ratios):.2f} "
              f"({time.time() - started:.0f}s)", flush=True)
    out_path.write_text(
        json.dumps({"metric": METRIC, "matchings": matchings}, indent=2) + "\n"
    )
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
