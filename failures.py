"""Failure injection for experiment runs.

A run with a failure configured measures its experiments twice on the same
network: before the failure (intact), and after the failure once routing has
been recomputed around it (rerouted).
"""

import csv
import random

# Topology and routing combinations whose recovery after a failure we model.
# ECMP recomputes shortest paths, as BGP data center fabrics do (RFC 7938).
# Spraypoint is a link-state protocol, so every router recomputes its routes
# from the new topology (RNG paper).
SUPPORTED = {
    ("Azure Clos", "ECMP shortest path"),
    ("Clos fat-tree", "ECMP shortest path"),
    ("RNG random graph", "Spraypoint"),
}
MODES = ("node", "link")
PHASES = ("intact", "rerouted")


def _of_type(topology, kind):
    return sorted(n for n, a in topology.nodes(data=True) if a.get("type") == kind)


def _edge(u, v):
    return tuple(sorted((u, v), key=str))


def mininet_names(topology):
    """Map each topology node to its Mininet name (h1, h2, ..., s1, s2, ...).

    This uses the same numbering as fnss.to_mininet.
    """
    names = {}
    for kind, prefix in (("host", "h"), ("switch", "s")):
        for index, node in enumerate(_of_type(topology, kind), start=1):
            names[node] = f"{prefix}{index}"
    return names


def choose(topology, mode, count=1, seed=1, fraction=None):
    """Randomly pick what fails, and return (failed switches, failed links).

    In node mode, `count` switches fail along with all of their links. In link
    mode, `count` links between two switches fail. Instead of `count`,
    `fraction` gives the share of all switches or of all such links that
    fails, rounded to a whole number and never less than one. The same seed
    always picks the same elements of the same topology.
    """
    switches = _of_type(topology, "switch")
    if mode == "node":
        candidates = switches
    else:
        fabric = set(switches)
        candidates = sorted(
            {_edge(u, v) for u, v in topology.edges() if u in fabric and v in fabric},
            key=str,
        )
    if fraction is not None:
        count = max(1, int(fraction * len(candidates) + 0.5))
    if count > len(candidates):
        raise ValueError(
            f"Cannot fail {count} {mode}s: the topology has only {len(candidates)}"
        )
    chosen = random.Random(seed).sample(candidates, count)
    if mode == "link":
        return [], sorted(chosen, key=str)
    nodes = sorted(chosen, key=str)
    links = {_edge(node, neighbor) for node in nodes for neighbor in topology.neighbors(node)}
    return nodes, sorted(links, key=str)


def lost_hosts(topology, failed_switches):
    """Return the hosts attached to a failed switch; they lose all connectivity."""
    return {
        neighbor
        for switch in failed_switches
        for neighbor in topology.neighbors(switch)
        if topology.nodes[neighbor].get("type") == "host"
    }


def surviving(topology, failed_switches, failed_links):
    """Return a copy of the topology with the failed parts and lost hosts removed."""
    remaining = topology.copy()
    remaining.remove_edges_from(failed_links)
    remaining.remove_nodes_from(
        [*failed_switches, *lost_hosts(topology, failed_switches)]
    )
    return remaining


def apply(net, topology, failed_links):
    """Take the failed links down in the running Mininet network."""
    names = mininet_names(topology)
    for u, v in failed_links:
        net.configLinkStatus(names[u], names[v], "down")


def _rate(flow):
    return 0.0 if flow["flow_failed"] else float(flow["server_received_rate"] or 0.0)


SUMMARY_COLUMNS = (
    "experiment_index",
    "experiment",
    "active_fraction",
    "phase",
    "flow_count",
    "failed_flow_count",
    "offered_mbps",
    "delivered_mbps",
    "delivered_fraction_of_intact",
    "attached_flow_count",
    "attached_failed_flow_count",
    "attached_delivered_mbps",
    "attached_delivered_fraction_of_intact",
)


def _flow_totals(flows, prefix=""):
    return {
        f"{prefix}flow_count": len(flows),
        f"{prefix}failed_flow_count": sum(1 for flow in flows if flow["flow_failed"]),
        f"{prefix}delivered_mbps": sum(_rate(flow) for flow in flows),
    }


def _totals(result, lost):
    """Return one experiment's traffic totals in one phase, per active fraction.

    The UDP per-flow probe has no active fractions, so its totals are stored
    under None. Its `attached_` totals count only the flows whose two hosts
    still have their switch. Only the probe and the load sweep have totals;
    any other experiment returns nothing.
    """
    if "flows" in result:
        flows = result["flows"]
        attached = [
            flow
            for flow in flows
            if flow["source_host"] not in lost
            and flow["destination_host"] not in lost
        ]
        return {
            None: {
                **_flow_totals(flows),
                "offered_mbps": sum(float(flow["offered_mbps"]) for flow in flows),
                **_flow_totals(attached, "attached_"),
            }
        }
    return {
        row["active_fraction"]: {
            key: row[key]
            for key in (
                "flow_count",
                "failed_flow_count",
                "offered_mbps",
                "delivered_mbps",
            )
        }
        for row in result.get("measurements", [])
    }


def summarize(phase_results, lost, csv_path):
    """Write each experiment's traffic totals in every phase to a CSV file.

    `phase_results` maps each phase name to that phase's experiment results,
    and `lost` holds the Mininet names of hosts that lost their switch. Each
    row holds the totals of one experiment in one phase, and the delivered
    traffic as a fraction of what the experiment delivered in the intact
    phase. The load sweep gets one row per active fraction. Returns the rows.
    """
    rows = []
    for index, intact_result in enumerate(phase_results["intact"]):
        intact = _totals(intact_result, lost)
        for phase in PHASES:
            totals = _totals(phase_results[phase][index], lost)
            for active_fraction, values in totals.items():
                row = {
                    "experiment_index": index + 1,
                    "experiment": intact_result["name"],
                    "active_fraction": active_fraction,
                    "phase": phase,
                    **values,
                }
                for prefix in ("", "attached_"):
                    key = f"{prefix}delivered_mbps"
                    if key in values:
                        before = intact[active_fraction][key]
                        row[f"{prefix}delivered_fraction_of_intact"] = (
                            values[key] / before if before else None
                        )
                rows.append(row)
    with open(csv_path, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=SUMMARY_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return rows
