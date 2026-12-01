"""Max-concurrent-flow LP: the RNG paper's oversubscription evaluation.

Static, no Mininet and no traffic. Reproduces the method of the paper's
§9.1 / Fig. 11: for a random matching, solve a multi-commodity flow linear
program for the largest fraction ``lam`` of every flow's demand that can be
carried *simultaneously* without exceeding any link capacity. The
oversubscription ratio of that matching is ``1 / lam``; the paper reports the
worst value over random matchings (it used 100).

Each ToR is a source whose demand is its full host-link capacity (as in the
load sweep). One commodity per source, flows split arbitrarily (fluid):

    maximize   lam
    subject to for every commodity k = (s, t, D) and switch v != t:
                   sum_out f[k,a] - sum_in f[k,a] = lam * D   if v == s
                                                  = 0         otherwise
               for every directed arc a:  sum_k f[k,a] <= capacity(a)
               f >= 0

Path sets (``modes``):

* ``spraypoint`` -- the paper's LP. Commodity (s, t) may use the arcs from s
  to any fabric neighbour (spraying), then only Spraypoint's pointing next
  hops toward t (``next_hops`` from the protocol's ``compute_levels``).
* ``any_path`` -- every fabric arc: the best any routing could do on this
  graph (a routing-free upper bound).

Ratios reported per matching (``lam`` is solved with host-capacity demand):

* ``end_to_end_ratio_raw = 1 / lam`` (can be < 1 when the fabric has more
  uplink than host capacity), and ``end_to_end_oversubscription_ratio`` =
  max(1, raw), comparable with the load sweep's ``oversubscription_ratio``
  and the model's end-to-end value;
* ``mesh_oversubscription_ratio = raw / tor_ratio`` (the demand rescaled to
  each ToR's fabric uplink capacity), comparable with Model 7.3. Only defined
  when every ToR has the same host/uplink ratio, as RNG does.

``mean_hops`` is the flow-weighted path length of the optimal solution
(total arc flow / delivered flow); Lemma G.2 says the mesh ratio is at least
the mean path length.

Matchings (``traffic``):

* ``permutation`` -- each ToR sends to exactly one other ToR and receives from
  exactly one (a random derangement); the paper's "perfect unidirectional
  matching" (§9.1).
* ``pairs`` -- ToRs are paired and each pair exchanges traffic both ways, the
  pattern the load sweep's ToR matching uses. With an odd ToR count one ToR
  is left out.

A source with no Spraypoint path to its destination (possible on small
fabrics, see ``path_length``) cannot be served at all. Such commodities are
left out of the LP, counted in ``unreachable_commodities``, and the row is
marked ``valid = False``; ``inf`` is never written.
"""

import csv
import json
import random
import statistics
import time
from collections import defaultdict
from pathlib import Path

from routing.spraypoint import (
    DEFAULT_PARAMETERS,
    fabric_from_topology,
    load_protocol,
    protocol_parameters,
)

from . import oversubscription_model


MODES = ("spraypoint", "any_path")
TRAFFIC_PATTERNS = ("permutation", "pairs")
DEFAULT_PARAMETERS_LP = {
    "matchings": 10,
    "seed": 1,
    "traffic": "permutation",
    "modes": list(MODES),
}


def _linprog():
    try:
        from scipy.optimize import linprog
        from scipy.sparse import coo_matrix
    except ImportError as error:  # pragma: no cover - environment problem
        raise RuntimeError(
            "Max-concurrent-flow LP needs scipy: "
            "/home/rng/mininet-env/bin/python -m pip install scipy"
        ) from error
    return linprog, coo_matrix


def _validate(matchings, seed, traffic, modes):
    if not isinstance(matchings, int) or isinstance(matchings, bool) or matchings < 1:
        raise ValueError("matchings must be a positive integer")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    if traffic not in TRAFFIC_PATTERNS:
        raise ValueError(f"traffic must be one of: {', '.join(TRAFFIC_PATTERNS)}")
    if (
        not isinstance(modes, (list, tuple))
        or not modes
        or any(mode not in MODES for mode in modes)
        or len(set(modes)) != len(modes)
    ):
        raise ValueError(f"modes must be a non-empty list from: {', '.join(MODES)}")


def _fabric(topology):
    """Switch names (Mininet-style s1..), arc capacities, ToR capacities."""
    switches = sorted(
        node for node, attributes in topology.nodes(data=True)
        if attributes.get("type") == "switch"
    )
    name = {node: f"s{index}" for index, node in enumerate(switches, start=1)}

    capacity = defaultdict(float)  # directed arc -> Mbps
    host_capacity = defaultdict(float)
    uplink_capacity = defaultdict(float)
    for u, v, attributes in topology.edges(data=True):
        value = float(attributes["capacity"])
        if u in name and v in name:
            su, sv = name[u], name[v]
            capacity[(su, sv)] += value
            capacity[(sv, su)] += value
            uplink_capacity[su] += value
            uplink_capacity[sv] += value
        elif u in name or v in name:
            switch = name[u] if u in name else name[v]
            host_capacity[switch] += value

    tors = sorted(
        (switch for switch in host_capacity if host_capacity[switch] > 0),
        key=lambda switch: int(switch[1:]),
    )
    if len(tors) < 2:
        raise ValueError("Max-concurrent-flow LP needs at least two ToRs with hosts")
    return dict(capacity), dict(host_capacity), dict(uplink_capacity), tors


def _matching(tors, traffic, rng):
    """List of (source, destination) ToR pairs."""
    if traffic == "pairs":
        order = list(tors)
        rng.shuffle(order)
        pairs = []
        for a, b in zip(order[::2], order[1::2]):
            pairs.extend(((a, b), (b, a)))
        return pairs
    while True:  # rejection sampling: a uniform random derangement
        order = list(tors)
        rng.shuffle(order)
        if all(source != destination for source, destination in zip(tors, order)):
            return list(zip(tors, order))


def _spraypoint_arcs(fabric, levels_by_destination):
    """arcs(source, destination): spray from source, then pointing next hops."""
    pointing = {}
    for destination, levels in levels_by_destination.items():
        pointing[destination] = [
            (u, w) for u, hops in levels.next_hops.items() for w in hops
        ]

    def arcs(source, destination):
        candidates = set(pointing[destination])
        candidates.update((source, v) for v in fabric.neighbors(source))
        return _prune(candidates, source, destination)

    return arcs


def _prune(arcs, source, destination):
    """Keep only arcs on some source -> destination walk."""
    forward, backward = defaultdict(list), defaultdict(list)
    for u, w in arcs:
        forward[u].append(w)
        backward[w].append(u)

    def reach(start, edges, stop):
        # Flow ends at the destination, so never walk through it.
        seen, stack = {start}, [start]
        while stack:
            node = stack.pop()
            if node == stop:
                continue
            for nxt in edges[node]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    from_source = reach(source, forward, destination)
    to_destination = reach(destination, backward, source)
    if destination not in from_source:
        return []
    return sorted(
        (u, w) for u, w in arcs
        if u in from_source and w in to_destination and u != destination
    )


def solve(commodities, capacity):
    """Max concurrent flow. ``commodities``: [(source, dest, demand, arcs)].

    Returns (lam, total_arc_flow, delivered_flow, seconds).
    """
    linprog, coo_matrix = _linprog()
    arc_index = {arc: index for index, arc in enumerate(sorted(capacity))}

    columns = []  # (commodity, arc) for every flow variable; lam is last
    for k, (_, _, _, arcs) in enumerate(commodities):
        columns.extend((k, arc) for arc in arcs)
    lam = len(columns)

    eq_rows, eq_cols, eq_vals = [], [], []
    row_of = {}

    def row(k, node):
        key = (k, node)
        if key not in row_of:
            row_of[key] = len(row_of)
        return row_of[key]

    ub_rows, ub_cols = [], []
    for column, (k, (u, w)) in enumerate(columns):
        _, destination, _, _ = commodities[k]
        if u != destination:
            eq_rows.append(row(k, u)); eq_cols.append(column); eq_vals.append(1.0)
        if w != destination:
            eq_rows.append(row(k, w)); eq_cols.append(column); eq_vals.append(-1.0)
        ub_rows.append(arc_index[(u, w)]); ub_cols.append(column)
    for k, (source, _, demand, _) in enumerate(commodities):
        eq_rows.append(row(k, source)); eq_cols.append(lam); eq_vals.append(-demand)

    a_eq = coo_matrix(
        (eq_vals, (eq_rows, eq_cols)), shape=(len(row_of), lam + 1)
    ).tocsr()
    a_ub = coo_matrix(
        ([1.0] * len(ub_rows), (ub_rows, ub_cols)),
        shape=(len(arc_index), lam + 1),
    ).tocsr()
    b_ub = [capacity[arc] for arc in sorted(capacity)]
    cost = [0.0] * lam + [-1.0]

    start = time.perf_counter()
    result = linprog(
        cost, A_ub=a_ub, b_ub=b_ub, A_eq=a_eq, b_eq=[0.0] * len(row_of),
        bounds=(0, None), method="highs-ipm",
    )
    if result.status != 0:
        raise RuntimeError(f"LP solver failed: {result.message}")
    value = float(result.x[lam])

    # Phase 2: keep lam at its optimum and minimize total arc flow. Phase 1
    # alone may carry zero-cost detours or circulations, which would make
    # mean_hops meaningless; this yields the shortest flow achieving lam.
    if value > 0:
        bounds = [(0, None)] * lam + [(value * (1 - 1e-9), value)]
        shortest = linprog(
            [1.0] * lam + [0.0], A_ub=a_ub, b_ub=b_ub, A_eq=a_eq,
            b_eq=[0.0] * len(row_of), bounds=bounds, method="highs-ipm",
        )
        if shortest.status == 0:
            result = shortest
    seconds = time.perf_counter() - start

    total_arc_flow = float(sum(result.x[:lam]))
    delivered = value * sum(demand for _, _, demand, _ in commodities)
    return value, total_arc_flow, delivered, seconds


def _spread(values):
    values = [value for value in values if value is not None]
    if not values:
        return {"min": None, "median": None, "mean": None, "max": None}
    return {
        "min": min(values),
        "median": statistics.median(values),
        "mean": statistics.fmean(values),
        "max": max(values),
    }


def analyze(topology, routing, matchings=10, seed=1, traffic="permutation",
            modes=MODES):
    _validate(matchings, seed, traffic, modes)
    capacity, host_capacity, uplink_capacity, tors = _fabric(topology)

    tor_ratios = {
        tor: host_capacity[tor] / uplink_capacity[tor] for tor in tors
        if uplink_capacity.get(tor)
    }
    uniform_tor_ratio = (
        next(iter(tor_ratios.values()))
        if len(tor_ratios) == len(tors)
        and max(tor_ratios.values()) - min(tor_ratios.values()) < 1e-9
        else None
    )

    arc_sets = {"any_path": lambda source, destination: sorted(capacity)}
    params = None
    if "spraypoint" in modes:
        if routing.get("name") != "Spraypoint":
            raise ValueError(
                "Max-concurrent-flow LP mode 'spraypoint' requires "
                "routing.name to be 'Spraypoint'"
            )
        load_protocol()
        from spraypoint import SpraypointParams
        from spraypoint.levels import check_loop_free, compute_levels

        params = SpraypointParams(
            **{
                **DEFAULT_PARAMETERS,
                **protocol_parameters(routing.get("parameters")),
            }
        )
        fabric = fabric_from_topology(topology)
        levels = {}
        for destination in tors:
            levels[destination] = compute_levels(fabric, destination, params)
            check_loop_free(levels[destination])
        arc_sets["spraypoint"] = _spraypoint_arcs(fabric, levels)

    rows = []
    for index in range(matchings):
        pairs = _matching(tors, traffic, random.Random(seed + index))
        for mode in modes:
            commodities, unreachable = [], 0
            for source, destination in pairs:
                arcs = arc_sets[mode](source, destination)
                if not arcs:
                    unreachable += 1
                    continue
                commodities.append(
                    (source, destination, host_capacity[source], arcs)
                )
            row = {
                "matching": index,
                "seed": seed + index,
                "mode": mode,
                "commodities": len(pairs),
                "unreachable_commodities": unreachable,
                "flow_variables": sum(len(c[3]) for c in commodities),
                "valid": unreachable == 0 and bool(commodities),
                "concurrent_flow_fraction": None,
                "end_to_end_ratio_raw": None,
                "end_to_end_oversubscription_ratio": None,
                "mesh_oversubscription_ratio": None,
                "mean_hops": None,
                "solve_seconds": None,
            }
            if commodities:
                lam, arc_flow, delivered, seconds = solve(commodities, capacity)
                row["concurrent_flow_fraction"] = lam
                row["solve_seconds"] = seconds
                if lam > 0:
                    raw = 1 / lam
                    row["end_to_end_ratio_raw"] = raw
                    row["end_to_end_oversubscription_ratio"] = max(1.0, raw)
                    if uniform_tor_ratio:
                        row["mesh_oversubscription_ratio"] = raw / uniform_tor_ratio
                    row["mean_hops"] = arc_flow / delivered
                else:
                    row["valid"] = False
            rows.append(row)

    summary = {}
    for mode in modes:
        mode_rows = [row for row in rows if row["mode"] == mode]
        valid = [row for row in mode_rows if row["valid"]]
        summary[mode] = {
            "matchings": len(mode_rows),
            "valid_matchings": len(valid),
            # The paper reports the worst (largest) ratio over matchings.
            "worst_mesh_oversubscription_ratio": max(
                (row["mesh_oversubscription_ratio"] for row in valid
                 if row["mesh_oversubscription_ratio"] is not None),
                default=None,
            ),
            "worst_end_to_end_oversubscription_ratio": max(
                (row["end_to_end_oversubscription_ratio"] for row in valid
                 if row["end_to_end_oversubscription_ratio"] is not None),
                default=None,
            ),
            "mesh_oversubscription_ratio": _spread(
                [row["mesh_oversubscription_ratio"] for row in valid]
            ),
            "end_to_end_oversubscription_ratio": _spread(
                [row["end_to_end_oversubscription_ratio"] for row in valid]
            ),
            "mean_hops": _spread([row["mean_hops"] for row in valid]),
            "solve_seconds": _spread([row["solve_seconds"] for row in mode_rows]),
        }

    result = {
        "definition": (
            "max concurrent flow: largest fraction of every ToR's host-link "
            "demand that a random matching can carry at once without "
            "exceeding link capacities (fluid, arbitrary splitting); "
            "oversubscription = 1 / fraction"
        ),
        "capacity_unit": "Mbps",
        "traffic": traffic,
        "matchings": matchings,
        "seed": seed,
        "modes": list(modes),
        "tor_count": len(tors),
        "tor_oversubscription_ratio": uniform_tor_ratio,
        "summary": summary,
        "rows": rows,
    }

    # Model 7.3 alongside, when it applies (RNG + Spraypoint, l = 1).
    if params is not None and all(
        attributes.get("layer") == "rng"
        for _, attributes in topology.nodes(data=True)
        if attributes.get("type") == "switch"
    ) and params.l in (None, 1):
        n, d, tor_ratio = oversubscription_model._rng_parameters(topology)
        model = oversubscription_model.predict(n, d, params.p, params.h, tor_ratio)
        result["model"] = {
            "mesh_oversubscription_ratio": model["mesh_oversubscription_ratio"],
            "end_to_end_oversubscription_ratio": model.get(
                "end_to_end_oversubscription_ratio"
            ),
            "in_regime": model["regime"]["in_regime"],
        }
    return result


CSV_COLUMNS = (
    "matching", "seed", "mode", "commodities", "unreachable_commodities",
    "flow_variables", "valid", "concurrent_flow_fraction",
    "end_to_end_ratio_raw", "end_to_end_oversubscription_ratio",
    "mesh_oversubscription_ratio", "mean_hops", "solve_seconds",
)


def run(topology, output_dir, routing, matchings=10, seed=1,
        traffic="permutation", modes=MODES):
    """Solve the LP for each random matching; write CSV + JSON."""
    result = analyze(topology, routing, matchings=matchings, seed=seed,
                     traffic=traffic, modes=tuple(modes))
    result["routing"] = {
        "name": routing.get("name"),
        "parameters": dict(routing.get("parameters") or {}),
    }
    output_dir = Path(output_dir)
    csv_path = output_dir / "max-concurrent-flow.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in result["rows"]:
            writer.writerow({
                key: ("" if row[key] is None else row[key]) for key in CSV_COLUMNS
            })
    json_path = output_dir / "max-concurrent-flow.json"
    json_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    return {
        key: value for key, value in result.items() if key != "rows"
    } | {"csv_file": csv_path.name, "json_file": json_path.name}
