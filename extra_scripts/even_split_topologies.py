"""Even-split (plain ECMP) oversubscription ratio for any topology in the menu.

Same fluid model as even_split_ratio.py (as if every flow had unlimited ECMP
streams), but routing is "ECMP shortest path": every switch splits traffic
evenly over all neighbours one hop closer to the destination ToR. Use it to
compare RNG with the Clos topologies under the same, realistic, routing.

Optionally also solves the LP over any path (`--lp`, the best any routing
could do on that graph) - only for small graphs, it gets slow quickly.

Needs the Mininet venv (run_experiment imports Mininet), no root:

    ~/mininet-env/bin/python extra_scripts/even_split_topologies.py \
        "Clos fat-tree" '{"radix": 16, "tors": 48}'
    ~/mininet-env/bin/python extra_scripts/even_split_topologies.py \
        "RNG random graph" '{"n": 210, "d": 21, "hosts_per_switch": 1, "fabric_link_mbps": 0.476}'

The matchings are the LP's "pairs" matchings (ToR pairs, seed, seed+1, ...),
the same ones the rate search uses.
"""

import argparse
import json
import random
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_experiment as rx  # noqa: E402
from experiments.oversub_tests import max_concurrent_flow as mcf  # noqa: E402


def distances_to(adjacency, destination):
    distance = {destination: 0}
    queue = deque([destination])
    while queue:
        node = queue.popleft()
        for neighbour in adjacency[node]:
            if neighbour not in distance:
                distance[neighbour] = distance[node] + 1
                queue.append(neighbour)
    return distance


def ecmp_even_split_ratio(capacity, host_capacity, adjacency, pairs, cache):
    """Max link utilisation with even ECMP splits over shortest paths."""
    load = defaultdict(float)
    for source, destination in pairs:
        if destination not in cache:
            distance = distances_to(adjacency, destination)
            cache[destination] = {
                node: [n for n in adjacency[node]
                       if distance.get(n, 1e9) == distance[node] - 1]
                for node in distance if node != destination
            }
        hops = cache[destination]
        rate = host_capacity[source]
        mass = {source: 1.0}
        # Loads add up linearly, so the order nodes are split in does not
        # matter; shortest-path next hops always get closer, so it ends.
        while mass:
            node = next(iter(mass))
            amount = mass.pop(node)
            if node == destination:
                continue
            for nxt in hops[node]:
                share = amount / len(hops[node])
                load[(node, nxt)] += rate * share
                mass[nxt] = mass.get(nxt, 0.0) + share
    return max(load[arc] / capacity[arc] for arc in load)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("topology", help="menu name, e.g. 'Clos fat-tree'")
    parser.add_argument("parameters", help="builder parameters as JSON")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--matchings", type=int, default=3)
    parser.add_argument("--lp", action="store_true",
                        help="also solve the any-path LP (small graphs only)")
    args = parser.parse_args()

    started = time.time()
    topology = rx.TOPOLOGIES[args.topology]["builder"](
        **json.loads(args.parameters)
    )
    capacity, host_capacity, uplink, tors = mcf._fabric(topology)
    adjacency = defaultdict(list)
    for u, v in capacity:
        adjacency[u].append(v)
    tor_ratio = max(host_capacity[t] / uplink[t] for t in tors)
    switches = len(adjacency)
    print(f"{args.topology} {args.parameters}: {len(tors)} ToRs, "
          f"{switches} switches, ToR host/uplink {tor_ratio:.2f}", flush=True)

    cache, ratios = {}, []
    for seed in range(args.seed, args.seed + args.matchings):
        pairs = mcf._matching(tors, "pairs", random.Random(seed))
        ratio = ecmp_even_split_ratio(
            capacity, host_capacity, adjacency, pairs, cache
        )
        ratios.append(ratio)
        print(f"  matching seed {seed}: ECMP even-split ratio {ratio:.2f}",
              flush=True)
    summary = {"topology": args.topology,
               "parameters": json.loads(args.parameters),
               "tors": len(tors), "switches": switches,
               "ecmp_even_split_worst": max(ratios),
               "ecmp_even_split": ratios}
    if args.lp:
        analysis = mcf.analyze(
            topology, {"name": "ECMP shortest path"},
            matchings=args.matchings, seed=args.seed, traffic="pairs",
            modes=["any_path"],
        )
        lp = [row["mesh_oversubscription_ratio"] for row in analysis["rows"]]
        summary["lp_any_path_worst"] = max(lp)
        print(f"  LP any path: {', '.join(f'{x:.2f}' for x in lp)}")
    print(json.dumps(summary))
    print(f"  ({time.time() - started:.0f}s)")


if __name__ == "__main__":
    main()
