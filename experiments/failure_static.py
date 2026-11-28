"""Static failure test: degrade a topology and compare ToR-pair capacity.

No Mininet, no root, no traffic. For each failure set it removes the
requested links or switches from a copy of the topology and measures what is
left:

* which ToR pairs are still connected,
* how many edge-disjoint paths each surviving pair has (the paper's Fig. 12
  min-cut view),
* how much aggregate pair capacity is left versus the unfailed topology,
* the worst per-pair capacity loss.

Failure sets can be explicit or sampled:

    failure_mode  explicit | random_links | random_switches
    failures      explicit list of sets, each a list of
                  {"type": "link", "source": ..., "target": ...} or
                  {"type": "switch", "node": ...}
    failure_count number of elements per random set
    failure_sets  number of random sets
    failure_seed  base seed for sampling
    link_scope    fabric (switch-switch) | uplink (ToR-facing) | all
    switch_layers optional list of layers to sample, e.g. ["spine"]

The output is `failure-summary.csv` (one row per failure set plus a baseline)
and `failure-pairs.csv` (per ToR pair), both without `inf` values.
"""

import csv
import itertools
import json
import math
import random
import statistics
from pathlib import Path

import networkx as nx


FAILURE_MODES = ("explicit", "random_links", "random_switches")
LINK_SCOPES = ("fabric", "uplink", "all")
DEFAULT_PARAMETERS = {
    "failure_mode": "random_links",
    "failure_count": 1,
    "failure_sets": 1,
    "failure_seed": 1,
    "link_scope": "fabric",
    "switch_layers": [],
    "failures": [],
    "pair_sample": 32,
    "pair_seed": 1,
}


def _capacity(attributes, source, target):
    value = attributes.get("capacity")
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(
            f"Link {source!r} - {target!r} must have a positive finite "
            "capacity in Mbps"
        )
    return float(value)


def _is_host(topology, node):
    return topology.nodes[node].get("type") == "host"


def _is_switch(topology, node):
    return topology.nodes[node].get("type") == "switch"


def _tor_offer(topology):
    """Switches with host links mapped to their aggregate host capacity."""
    offer = {}
    for source, target, attributes in topology.edges(data=True):
        if _is_host(topology, source) == _is_host(topology, target):
            continue
        tor = target if _is_host(topology, source) else source
        offer[tor] = offer.get(tor, 0.0) + _capacity(
            attributes, source, target
        )
    return offer


def _fabric_graph(topology):
    graph = nx.Graph()
    for source, target, attributes in topology.edges(data=True):
        graph.add_edge(
            source,
            target,
            capacity=_capacity(attributes, source, target),
        )
    return graph


def _directed_fabric(graph):
    directed = nx.DiGraph()
    for source, target, attributes in graph.edges(data=True):
        capacity = attributes["capacity"]
        directed.add_edge(source, target, capacity=capacity)
        directed.add_edge(target, source, capacity=capacity)
    return directed


def _pair_metrics(graph, directed, source, target):
    try:
        paths = list(nx.edge_disjoint_paths(graph, source, target))
    except nx.NetworkXNoPath:
        paths = []
    if not paths:
        return 0, 0.0, None
    capacity, _flow = nx.maximum_flow(directed, source, target)
    hops = [len(path) - 1 for path in paths]
    return len(paths), float(capacity), min(hops)


def _baseline(topology, tors, pairs, graph, directed):
    rows = []
    for source, target in pairs:
        paths, capacity, hops = _pair_metrics(
            graph, directed, source, target
        )
        rows.append(
            {
                "source": source,
                "destination": target,
                "edge_disjoint_paths": paths,
                "pair_capacity_mbps": capacity,
                "shortest_path_hops": hops,
            }
        )
    connected = [row for row in rows if row["pair_capacity_mbps"] > 0]
    return {
        "rows": rows,
        "tor_count": len(tors),
        "pair_count": len(rows),
        "connected_pairs": len(connected),
        "disconnected_pairs": len(rows) - len(connected),
        "total_pair_capacity_mbps": sum(
            row["pair_capacity_mbps"] for row in connected
        ),
        "min_pair_capacity_mbps": min(
            (row["pair_capacity_mbps"] for row in connected), default=None
        ),
        "median_pair_capacity_mbps": (
            statistics.median(
                row["pair_capacity_mbps"] for row in connected
            )
            if connected
            else None
        ),
        "min_edge_disjoint_paths": min(
            (row["edge_disjoint_paths"] for row in connected), default=None
        ),
        "median_edge_disjoint_paths": (
            statistics.median(
                row["edge_disjoint_paths"] for row in connected
            )
            if connected
            else None
        ),
    }


def _apply_failure(topology, failure_spec):
    failed = topology.copy()
    removed_hosts = 0
    for failure in failure_spec:
        failure_type = failure["type"]
        if failure_type == "link":
            source = failure["source"]
            target = failure["target"]
            if not failed.has_edge(source, target):
                raise ValueError(
                    f"Failure link {source!r} - {target!r} is not in the "
                    "topology"
                )
            failed.remove_edge(source, target)
        elif failure_type == "switch":
            node = failure["node"]
            if node not in failed:
                raise ValueError(f"Failure switch {node!r} is not in the topology")
            if not _is_switch(failed, node):
                raise ValueError(f"Node {node!r} is not a switch")
            hosts = [
                neighbour
                for neighbour in failed.neighbors(node)
                if _is_host(failed, neighbour)
            ]
            failed.remove_node(node)
            for host in hosts:
                if host in failed and failed.degree(host) == 0:
                    failed.remove_node(host)
                    removed_hosts += 1
        elif failure_type == "host":
            node = failure["node"]
            if node not in failed:
                raise ValueError(f"Failure host {node!r} is not in the topology")
            if not _is_host(failed, node):
                raise ValueError(f"Node {node!r} is not a host")
            failed.remove_node(node)
            removed_hosts += 1
        else:
            raise ValueError(
                f"Unknown failure type {failure_type!r}; expected link, "
                "switch or host"
            )
    return failed, removed_hosts


def _variant_metrics(topology, baseline_rows):
    graph = _fabric_graph(topology)
    directed = _directed_fabric(graph)
    detail = []
    connected = []
    disconnected = 0
    removed_endpoint = 0
    for row in baseline_rows:
        source = row["source"]
        target = row["destination"]
        if source not in graph or target not in graph:
            removed_endpoint += 1
            detail.append(
                {
                    "source": source,
                    "destination": target,
                    "connected": 0,
                    "removed_endpoint": 1,
                    "baseline_edge_disjoint_paths": row[
                        "edge_disjoint_paths"
                    ],
                    "edge_disjoint_paths": None,
                    "baseline_pair_capacity_mbps": row[
                        "pair_capacity_mbps"
                    ],
                    "pair_capacity_mbps": None,
                    "capacity_loss_fraction": None,
                    "shortest_path_hops": None,
                }
            )
            continue
        paths, capacity, hops = _pair_metrics(
            graph, directed, source, target
        )
        is_connected = capacity > 0
        loss = None
        if is_connected and row["pair_capacity_mbps"] > 0:
            loss = 1.0 - capacity / row["pair_capacity_mbps"]
            connected.append((capacity, loss, paths))
        elif not is_connected:
            disconnected += 1
        detail.append(
            {
                "source": source,
                "destination": target,
                "connected": int(is_connected),
                "removed_endpoint": 0,
                "baseline_edge_disjoint_paths": row["edge_disjoint_paths"],
                "edge_disjoint_paths": paths,
                "baseline_pair_capacity_mbps": row["pair_capacity_mbps"],
                "pair_capacity_mbps": capacity,
                "capacity_loss_fraction": loss,
                "shortest_path_hops": hops,
            }
        )

    switches = [
        node
        for node in topology.nodes
        if _is_switch(topology, node)
    ]
    fabric = graph.subgraph(switches)
    total_capacity = sum(item[0] for item in connected)
    baseline_capacity = sum(
        row["pair_capacity_mbps"]
        for row in baseline_rows
        if row["source"] in graph and row["destination"] in graph
        and row["pair_capacity_mbps"] > 0
    )
    capacity_loss = (
        1.0 - total_capacity / baseline_capacity
        if baseline_capacity > 0
        else None
    )
    return {
        "connected_pairs": len(connected),
        "disconnected_pairs": disconnected,
        "removed_endpoint_pairs": removed_endpoint,
        "pair_capacity_loss_fraction": capacity_loss,
        "worst_pair_capacity_loss_fraction": max(
            (item[1] for item in connected), default=None
        ),
        "total_pair_capacity_mbps": total_capacity,
        "min_pair_capacity_mbps": min(
            (item[0] for item in connected), default=None
        ),
        "median_pair_capacity_mbps": (
            statistics.median(item[0] for item in connected)
            if connected
            else None
        ),
        "min_edge_disjoint_paths": min(
            (item[2] for item in connected), default=None
        ),
        "median_edge_disjoint_paths": (
            statistics.median(item[2] for item in connected)
            if connected
            else None
        ),
        "switch_count": sum(
            1 for node in topology.nodes if _is_switch(topology, node)
        ),
        "link_count": topology.number_of_edges(),
        "fabric_components": (
            nx.number_connected_components(fabric) if fabric else 0
        ),
        "detail": detail,
    }


def _link_candidates(topology, scope):
    if scope not in LINK_SCOPES:
        raise ValueError(
            f"link_scope must be one of: {', '.join(LINK_SCOPES)}"
        )
    tors = set(_tor_offer(topology))
    links = []
    for source, target in topology.edges():
        if _is_host(topology, source) or _is_host(topology, target):
            if scope == "all":
                links.append((source, target))
            continue
        if scope == "uplink" and source not in tors and target not in tors:
            continue
        links.append((source, target))
    return links


def _switch_candidates(topology, layers):
    layers = set(layers)
    return [
        node
        for node in topology.nodes
        if _is_switch(topology, node)
        and (not layers or topology.nodes[node].get("layer") in layers)
    ]


def _random_sets(candidates, count, sets, seed, label):
    if count > len(candidates):
        raise ValueError(
            f"failure_count {count} exceeds the {len(candidates)} eligible "
            f"{label}"
        )
    return [
        random.Random(seed + index).sample(candidates, count)
        for index in range(sets)
    ]


def _failure_sets(topology, parameters):
    mode = parameters["failure_mode"]
    if mode not in FAILURE_MODES:
        raise ValueError(
            f"failure_mode must be one of: {', '.join(FAILURE_MODES)}"
        )
    if mode == "explicit":
        failures = parameters["failures"]
        if not isinstance(failures, list) or not failures:
            raise ValueError(
                "failure_mode=explicit requires a non-empty failures list"
            )
        for failure_set in failures:
            if not isinstance(failure_set, list) or not failure_set:
                raise ValueError(
                    "each failures entry must be a non-empty list of "
                    "failure objects"
                )
            for failure in failure_set:
                if not isinstance(failure, dict) or "type" not in failure:
                    raise ValueError(
                        "each failure must be an object with a type"
                    )
        return [
            (f"explicit-{index:02d}", failure_set)
            for index, failure_set in enumerate(failures, start=1)
        ]

    count = parameters["failure_count"]
    sets = parameters["failure_sets"]
    seed = parameters["failure_seed"]
    if mode == "random_links":
        candidates = _link_candidates(topology, parameters["link_scope"])
        sampled = _random_sets(candidates, count, sets, seed, "links")
        return [
            (
                f"random_links-{index:02d}",
                [
                    {"type": "link", "source": source, "target": target}
                    for source, target in failure_set
                ],
            )
            for index, failure_set in enumerate(sampled, start=1)
        ]

    candidates = _switch_candidates(topology, parameters["switch_layers"])
    sampled = _random_sets(candidates, count, sets, seed, "switches")
    return [
        (
            f"random_switches-{index:02d}",
            [{"type": "switch", "node": node} for node in failure_set],
        )
        for index, failure_set in enumerate(sampled, start=1)
    ]


def _validate_parameters(parameters, baseline_rows):
    if not isinstance(parameters["failure_count"], int) or isinstance(
        parameters["failure_count"], bool
    ) or parameters["failure_count"] < 1:
        raise ValueError("failure_count must be a positive integer")
    if not isinstance(parameters["failure_sets"], int) or isinstance(
        parameters["failure_sets"], bool
    ) or parameters["failure_sets"] < 1:
        raise ValueError("failure_sets must be a positive integer")
    if not isinstance(parameters["failure_seed"], int) or isinstance(
        parameters["failure_seed"], bool
    ):
        raise ValueError("failure_seed must be an integer")
    if parameters["link_scope"] not in LINK_SCOPES:
        raise ValueError(
            f"link_scope must be one of: {', '.join(LINK_SCOPES)}"
        )
    if not isinstance(parameters["switch_layers"], list) or any(
        not isinstance(layer, str) for layer in parameters["switch_layers"]
    ):
        raise ValueError("switch_layers must be a list of layer names")
    if not isinstance(parameters["pair_sample"], int) or isinstance(
        parameters["pair_sample"], bool
    ) or parameters["pair_sample"] < 1:
        raise ValueError("pair_sample must be a positive integer")
    if not isinstance(parameters["pair_seed"], int) or isinstance(
        parameters["pair_seed"], bool
    ):
        raise ValueError("pair_seed must be an integer")
    if not baseline_rows:
        raise ValueError("topology has no ToR pairs to analyze")


def _write_csv(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


SUMMARY_COLUMNS = (
    "failure_id",
    "connected_pairs",
    "disconnected_pairs",
    "removed_endpoint_pairs",
    "removed_hosts",
    "pair_capacity_loss_fraction",
    "worst_pair_capacity_loss_fraction",
    "total_pair_capacity_mbps",
    "min_pair_capacity_mbps",
    "median_pair_capacity_mbps",
    "min_edge_disjoint_paths",
    "median_edge_disjoint_paths",
    "failure_mode",
    "failure_count",
    "failure_seed",
    "failed_elements",
    "switch_count",
    "link_count",
    "fabric_components",
    "pair_count",
    "valid",
)

PAIR_COLUMNS = (
    "failure_id",
    "source",
    "destination",
    "connected",
    "removed_endpoint",
    "baseline_edge_disjoint_paths",
    "edge_disjoint_paths",
    "baseline_pair_capacity_mbps",
    "pair_capacity_mbps",
    "capacity_loss_fraction",
    "shortest_path_hops",
)


def run(topology, output_dir, status=None, **parameters):
    parameters = {**DEFAULT_PARAMETERS, **parameters}
    tors = sorted(_tor_offer(topology))
    if len(tors) < 2:
        raise ValueError("topology needs at least two ToRs for a failure test")

    pairs = list(itertools.combinations(tors, 2))
    if len(pairs) > parameters["pair_sample"]:
        pairs = random.Random(parameters["pair_seed"]).sample(
            pairs, parameters["pair_sample"]
        )
        pairs.sort()
    graph = _fabric_graph(topology)
    directed = _directed_fabric(graph)

    phase = status.phase if status is not None else _null_phase
    with phase("static failure analysis"):
        baseline = _baseline(topology, tors, pairs, graph, directed)
        _validate_parameters(parameters, baseline["rows"])
        failure_sets = _failure_sets(topology, parameters)

        summary_rows = [
            {
                "failure_id": "baseline",
                "connected_pairs": baseline["connected_pairs"],
                "disconnected_pairs": baseline["disconnected_pairs"],
                "removed_endpoint_pairs": 0,
                "removed_hosts": 0,
                "pair_capacity_loss_fraction": 0.0,
                "worst_pair_capacity_loss_fraction": 0.0,
                "total_pair_capacity_mbps": baseline[
                    "total_pair_capacity_mbps"
                ],
                "min_pair_capacity_mbps": baseline[
                    "min_pair_capacity_mbps"
                ],
                "median_pair_capacity_mbps": baseline[
                    "median_pair_capacity_mbps"
                ],
                "min_edge_disjoint_paths": baseline[
                    "min_edge_disjoint_paths"
                ],
                "median_edge_disjoint_paths": baseline[
                    "median_edge_disjoint_paths"
                ],
                "failure_mode": "none",
                "failure_count": 0,
                "failure_seed": "",
                "failed_elements": "[]",
                "switch_count": sum(
                    1
                    for node in topology.nodes
                    if _is_switch(topology, node)
                ),
                "link_count": topology.number_of_edges(),
                "fabric_components": nx.number_connected_components(
                    graph.subgraph(
                        [
                            node
                            for node in topology.nodes
                            if _is_switch(topology, node)
                        ]
                    )
                ),
                "pair_count": baseline["pair_count"],
                "valid": int(baseline["connected_pairs"] > 0),
            }
        ]
        pair_rows = [
            {
                "failure_id": "baseline",
                "source": row["source"],
                "destination": row["destination"],
                "connected": int(row["pair_capacity_mbps"] > 0),
                "removed_endpoint": 0,
                "baseline_edge_disjoint_paths": row[
                    "edge_disjoint_paths"
                ],
                "edge_disjoint_paths": row["edge_disjoint_paths"],
                "baseline_pair_capacity_mbps": row["pair_capacity_mbps"],
                "pair_capacity_mbps": row["pair_capacity_mbps"],
                "capacity_loss_fraction": 0.0,
                "shortest_path_hops": row["shortest_path_hops"],
            }
            for row in baseline["rows"]
        ]
        variants = []
        for failure_id, failure_set in failure_sets:
            failed_topology, removed_hosts = _apply_failure(
                topology, failure_set
            )
            metrics = _variant_metrics(
                failed_topology, baseline["rows"]
            )
            detail = metrics.pop("detail")
            summary_rows.append(
                {
                    "failure_id": failure_id,
                    **metrics,
                    "failure_mode": parameters["failure_mode"],
                    "failure_count": len(failure_set),
                    "failure_seed": parameters["failure_seed"],
                    "failed_elements": json.dumps(
                        failure_set, sort_keys=True, separators=(",", ":")
                    ),
                    "switch_count": metrics["switch_count"],
                    "link_count": metrics["link_count"],
                    "fabric_components": metrics["fabric_components"],
                    "pair_count": baseline["pair_count"],
                    "valid": int(metrics["connected_pairs"] > 0),
                    "removed_hosts": removed_hosts,
                }
            )
            pair_rows.extend(
                {"failure_id": failure_id, **row} for row in detail
            )
            variants.append(
                {
                    "failure_id": failure_id,
                    "failed_elements": failure_set,
                    "removed_hosts": removed_hosts,
                    **metrics,
                }
            )

    output_dir = Path(output_dir)
    summary_csv = output_dir / "failure-summary.csv"
    pair_csv = output_dir / "failure-pairs.csv"
    _write_csv(summary_csv, SUMMARY_COLUMNS, summary_rows)
    _write_csv(pair_csv, PAIR_COLUMNS, pair_rows)

    return {
        "failure_mode": parameters["failure_mode"],
        "failure_count": parameters["failure_count"],
        "failure_sets": len(failure_sets),
        "failure_seed": parameters["failure_seed"],
        "baseline": {
            key: value
            for key, value in baseline.items()
            if key != "rows"
        },
        "variants": variants,
        "csv_file": summary_csv.name,
        "pair_csv_file": pair_csv.name,
    }


class _NullPhase:
    def __call__(self, *args, **kwargs):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _null_phase(*args, **kwargs):
    return _NullPhase()
