"""Even-split (plain ECMP) ratio for the paper's three traffic patterns.

Our version of the paper's Figure 13 (section 9.3), but with even splits
instead of the LP's best split. ToR-level traffic, active fraction f:

  matching(f): f*n ToRs paired at random; each sends its full rate to its
               partner (f=1 is the matching used everywhere else).
  clique(f):   k=f*n ToRs; each sends 1/(k-1) of its rate to each other one.
  hubs(f):     f*n hubs exchange equal flows of 1/(n-1) of the rate with
               every other ToR, both directions, so a hub's row and column
               sum to its rate (non-hubs talk only to hubs).

Ratio r = max link load / capacity (r <= 1: carried at full rate). Routing:
Spraypoint (spray evenly to all fabric neighbours, then split evenly over
pointing next hops) or ECMP (split evenly over shortest-path next hops).
Loads add up linearly, so each destination's traffic from all its sources is
propagated in one pass; that keeps clique at 960 ToRs fast.

Needs the Mininet venv (imports run_experiment), no root:

    ~/mininet-env/bin/python extra_scripts/even_split_patterns.py \
        "Clos fat-tree" '{"radix": 128, "tors": 960}' --routing ecmp
    ~/mininet-env/bin/python extra_scripts/even_split_patterns.py \
        "RNG random graph" '{"n": 960, "d": 64, "hosts_per_switch": 1, "fabric_link_mbps": 0.15625}' \
        --routing spraypoint -p 4 -H 2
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

FRACTIONS = [0.05, 0.1, 0.2, 0.4, 0.6, 0.8, 1.0]


def demands(pattern, tors, fraction, seed):
    """{destination: [(source, amount as a fraction of the ToR rate)]}."""
    rnd = random.Random(seed)
    n = len(tors)
    by_destination = defaultdict(list)
    if pattern == "matching":
        if fraction >= 1:
            pairs = mcf._matching(tors, "pairs", random.Random(seed))
        else:
            k = max(2, int(round(fraction * n)) // 2 * 2)
            active = rnd.sample(tors, k)
            pairs = []
            for a, b in zip(active[::2], active[1::2]):
                pairs += [(a, b), (b, a)]
        for source, destination in pairs:
            by_destination[destination].append((source, 1.0))
    elif pattern == "clique":
        k = max(2, int(round(fraction * n)))
        active = rnd.sample(tors, k)
        share = 1.0 / (k - 1)
        for destination in active:
            by_destination[destination] = [
                (source, share) for source in active if source != destination
            ]
    elif pattern == "hubs":
        k = max(1, int(round(fraction * n)))
        hubs = set(rnd.sample(tors, k))
        share = 1.0 / (n - 1)
        for destination in tors:
            sources = tors if destination in hubs else hubs
            by_destination[destination] = [
                (source, share) for source in sources if source != destination
            ]
    else:
        raise ValueError(pattern)
    return by_destination


def topological(next_hops, start_nodes):
    """Nodes reachable from start_nodes in an order where u comes before v
    whenever v is a next hop of u (next hops form a loop-free DAG)."""
    seen, order = set(), []
    for start in start_nodes:
        if start in seen:
            continue
        stack = [(start, iter(next_hops.get(start, ())))]
        seen.add(start)
        while stack:
            node, children = stack[-1]
            for child in children:
                if child not in seen:
                    seen.add(child)
                    stack.append((child, iter(next_hops.get(child, ()))))
                    break
            else:
                stack.pop()
                order.append(node)
    order.reverse()
    return order


def ratio(by_destination, capacity, rate, spray_neighbours, next_hops_for):
    load = defaultdict(float)
    for destination, sources in by_destination.items():
        hops = next_hops_for(destination)
        mass = defaultdict(float)
        for source, amount in sources:
            if spray_neighbours is None:          # ECMP: start at the source
                mass[source] += amount
                continue
            neighbours = spray_neighbours[source]  # Spraypoint: spray first
            share = amount / len(neighbours)
            for neighbour in neighbours:
                load[(source, neighbour)] += share * rate
                mass[neighbour] += share
        for node in topological(hops, list(mass)):
            amount = mass.pop(node, 0.0)
            if node == destination or amount == 0.0:
                continue
            nxt = hops[node]
            share = amount / len(nxt)
            for hop in nxt:
                load[(node, hop)] += share * rate
                mass[hop] += share
    return max(value / capacity[arc] for arc, value in load.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("topology")
    parser.add_argument("parameters")
    parser.add_argument("--routing", choices=["ecmp", "spraypoint"],
                        required=True)
    parser.add_argument("-p", type=int, default=4)
    parser.add_argument("-H", type=int, default=2)
    parser.add_argument("--patterns", default="matching,clique,hubs")
    parser.add_argument("--fractions", default=",".join(map(str, FRACTIONS)))
    parser.add_argument("--matrices", type=int, default=3)
    parser.add_argument("--out", help="write all rows as JSON here")
    args = parser.parse_args()

    started = time.time()
    topology = rx.TOPOLOGIES[args.topology]["builder"](
        **json.loads(args.parameters)
    )
    capacity, host_capacity, _, tors = mcf._fabric(topology)
    rates = {host_capacity[t] for t in tors}
    if len(rates) != 1:
        raise ValueError("expects the same host capacity on every ToR")
    rate = rates.pop()
    adjacency = defaultdict(list)
    for u, v in capacity:
        adjacency[u].append(v)

    cache = {}
    if args.routing == "spraypoint":
        mcf.load_protocol()
        from spraypoint import SpraypointParams
        from spraypoint.levels import compute_levels

        params = SpraypointParams(
            **{**mcf.DEFAULT_PARAMETERS, "p": args.p, "h": args.H}
        )
        fabric = mcf.fabric_from_topology(topology)
        spray = {t: sorted(fabric.neighbors(t)) for t in tors}

        def next_hops_for(destination):
            if destination not in cache:
                cache[destination] = compute_levels(
                    fabric, destination, params
                ).next_hops
            return cache[destination]
    else:
        spray = None

        def next_hops_for(destination):
            if destination not in cache:
                distance = {destination: 0}
                queue = deque([destination])
                while queue:
                    node = queue.popleft()
                    for neighbour in adjacency[node]:
                        if neighbour not in distance:
                            distance[neighbour] = distance[node] + 1
                            queue.append(neighbour)
                cache[destination] = {
                    node: [x for x in adjacency[node]
                           if distance.get(x) == distance[node] - 1]
                    for node in distance if node != destination
                }
            return cache[destination]

    label = (f"{args.topology} {args.parameters} routing={args.routing}"
             + (f" p={args.p} h={args.H}" if spray else ""))
    print(label, flush=True)
    rows = []
    for pattern in args.patterns.split(","):
        for fraction in [float(x) for x in args.fractions.split(",")]:
            values = []
            for seed in range(1, args.matrices + 1):
                values.append(ratio(
                    demands(pattern, tors, fraction, seed), capacity, rate,
                    spray, next_hops_for,
                ))
            rows.append({"pattern": pattern, "fraction": fraction,
                         "worst": max(values),
                         "mean": sum(values) / len(values),
                         "values": values})
            print(f"  {pattern:8s} f={fraction:<5g} worst {max(values):6.2f}  "
                  f"mean {sum(values) / len(values):6.2f}  "
                  f"({time.time() - started:.0f}s)", flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps(
            {"label": label, "topology": args.topology,
             "parameters": json.loads(args.parameters),
             "routing": args.routing, "p": args.p, "h": args.H,
             "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
