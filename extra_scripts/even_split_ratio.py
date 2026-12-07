"""Oversubscription ratio of Spraypoint when switches split traffic evenly.

Real switches run Spraypoint with ECMP: every eligible next hop gets an equal
share, whatever happens further down the path. This script sends each random
matching through the Spraypoint next hops with that equal split (a fluid
model: as if each flow had unlimited ECMP streams) and reports the ratio
r = max link load / link capacity. Compare it with the model and the LP,
which both assume the best possible split.

No Mininet and no root. Run from the repo root:

    python3 extra_scripts/even_split_ratio.py -n 210 -d 21 -p 2 -H 1
    python3 extra_scripts/even_split_ratio.py -n 1000 -d 64 -p 4 -H 2

The matchings are the LP's "pairs" matchings (seed, seed+1, ...), which are
also the matchings the load sweep and rate search use for the same seed.
"""

import argparse
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.oversub_tests import max_concurrent_flow as mcf  # noqa: E402
from experiments.oversub_tests import oversubscription_model as model  # noqa: E402
from topologies import rng  # noqa: E402


def even_split_ratio(capacity, host_capacity, neighbours, next_hops, pairs):
    """Max link utilisation when every switch splits evenly over next hops."""
    load = defaultdict(float)
    for source, destination in pairs:
        rate = host_capacity[source]
        hops = next_hops(destination)
        mass = defaultdict(float)
        # Spray: equal share to every fabric neighbour of the source.
        for neighbour in neighbours[source]:
            share = 1 / len(neighbours[source])
            load[(source, neighbour)] += rate * share
            mass[neighbour] += share
        # Pointing: equal share to every next hop toward the destination.
        while True:
            pending = [
                node for node, amount in mass.items()
                if amount > 1e-15 and node != destination
            ]
            if not pending:
                break
            for node in pending:
                amount = mass.pop(node)
                for nxt in hops[node]:
                    share = amount / len(hops[node])
                    load[(node, nxt)] += rate * share
                    mass[nxt] += share
    return max(load[arc] / capacity[arc] for arc in load)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-n", type=int, default=210, help="ToRs")
    parser.add_argument("-d", type=int, default=21, help="fabric degree")
    parser.add_argument("-p", type=int, default=2, help="Spraypoint p")
    parser.add_argument("-H", type=int, default=1, help="Spraypoint h")
    parser.add_argument("--topology-seed", type=int, default=1)
    parser.add_argument("--seed", type=int, default=1, help="first matching seed")
    parser.add_argument("--matchings", type=int, default=3)
    args = parser.parse_args()

    started = time.time()
    # Fabric links sized so the ToR layer is not oversubscribed (ratio 1):
    # d fabric links together carry exactly the host rate.
    topology = rng.build_topology(
        n=args.n,
        d=args.d,
        hosts_per_switch=1,
        host_link_mbps=10,
        fabric_link_mbps=10 / args.d,
        seed=args.topology_seed,
    )
    capacity, host_capacity, _, tors = mcf._fabric(topology)
    mcf.load_protocol()
    from spraypoint import SpraypointParams
    from spraypoint.levels import compute_levels

    params = SpraypointParams(
        **{**mcf.DEFAULT_PARAMETERS, "p": args.p, "h": args.H}
    )
    fabric = mcf.fabric_from_topology(topology)
    neighbours = {tor: sorted(fabric.neighbors(tor)) for tor in tors}
    cache = {}

    def next_hops(destination):
        if destination not in cache:
            cache[destination] = compute_levels(
                fabric, destination, params
            ).next_hops
        return cache[destination]

    ratios = []
    for seed in range(args.seed, args.seed + args.matchings):
        pairs = mcf._matching(tors, "pairs", random.Random(seed))
        ratio = even_split_ratio(
            capacity, host_capacity, neighbours, next_hops, pairs
        )
        ratios.append(ratio)
        print(f"matching seed {seed}: even-split ratio {ratio:.2f}")
    predicted = model.mesh_model(args.n, args.d, args.p, args.H)
    print(
        f"n={args.n} d={args.d} p={args.p} h={args.H}: even split worst "
        f"{max(ratios):.2f}, model {predicted['mesh_oversubscription_ratio']:.2f} "
        f"({time.time() - started:.0f}s)"
    )


if __name__ == "__main__":
    main()
