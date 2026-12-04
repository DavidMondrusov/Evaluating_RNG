"""Static ECMP shortest-path length distribution between ToR switches."""

import csv
import statistics
from collections import Counter
from pathlib import Path

import networkx


def _spread(values):
    if not values:
        return {"min": None, "median": None, "mean": None, "max": None}
    return {
        "min": min(values),
        "median": statistics.median(values),
        "mean": statistics.fmean(values),
        "max": max(values),
    }


def analyze(topology):
    """Return shortest fabric-hop lengths for every ordered ToR pair."""
    hosts = {
        node
        for node, attributes in topology.nodes(data=True)
        if attributes.get("type") == "host"
    }
    tors = [
        node
        for node, attributes in topology.nodes(data=True)
        if attributes.get("type") == "switch"
        and any(neighbor in hosts for neighbor in topology.neighbors(node))
    ]
    if len(tors) < 2:
        raise ValueError(
            "Shortest path length analysis needs at least two ToR switches"
        )

    fabric = topology.subgraph(
        node
        for node, attributes in topology.nodes(data=True)
        if attributes.get("type") == "switch"
    )
    pair_hops = []
    unreachable_pairs = 0
    pair_count = len(tors) * (len(tors) - 1)

    for source in tors:
        distances = networkx.single_source_shortest_path_length(fabric, source)
        for target in tors:
            if source == target:
                continue
            hops = distances.get(target)
            if hops is None:
                unreachable_pairs += 1
            else:
                pair_hops.append(hops)

    hop_counts = Counter(pair_hops)
    reachable_pair_count = len(pair_hops)
    hop_distribution = []
    cumulative = 0.0
    for hops, count in sorted(hop_counts.items()):
        fraction = count / reachable_pair_count
        cumulative += fraction
        hop_distribution.append(
            {
                "hops": hops,
                "path_fraction": fraction,
                "cumulative_fraction": cumulative,
            }
        )

    return {
        "definition": (
            "shortest fabric-hop lengths between every ordered pair of ToR "
            "switches; ECMP paths for a pair all have this same length"
        ),
        "hop_unit": "fabric hops between ToR switches",
        "tor_count": len(tors),
        "source_destination_pairs": pair_count,
        "unreachable_pairs": unreachable_pairs,
        "unreachable_fraction": unreachable_pairs / pair_count,
        "hop_distribution": hop_distribution,
        "mean_hops": statistics.fmean(pair_hops) if pair_hops else None,
        "median_hops": statistics.median(pair_hops) if pair_hops else None,
        "max_hops": max(pair_hops) if pair_hops else None,
        "pair_mean_hops": _spread(pair_hops),
    }


def run(topology, output_dir):
    """Analyze and write ``shortest-path-length-distribution.csv``."""
    result = analyze(topology)
    csv_path = Path(output_dir) / "shortest-path-length-distribution.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=("hops", "path_fraction", "cumulative_fraction"),
        )
        writer.writeheader()
        writer.writerows(result["hop_distribution"])

    result["routing"] = {"name": "ECMP shortest path"}
    result["csv_file"] = csv_path.name
    return result
