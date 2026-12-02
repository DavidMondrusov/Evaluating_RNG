"""Failure injection for experiment runs.

A run with a failure configured measures its experiments twice on the same
network: before the failure (intact), and after the failure once routing has
been recomputed around it (rerouted).
"""

import csv
import random

from mininet_batch import link_is_up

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


def without_lost_hosts(topology, flows, lost):
    """Return the topology and the traffic flows without the lost hosts.

    After the failure, a run measures only traffic between hosts that keep
    their switch. Traffic of a host on a failed switch is lost in any network,
    so it says nothing about the rest of the network.
    """
    remaining = topology.copy()
    remaining.remove_nodes_from(lost)
    if flows is not None:
        flows = {
            flow_id: flow
            for flow_id, flow in flows.items()
            if flow[0] not in lost and flow[1] not in lost
        }
    return remaining, flows


def apply(net, topology, failed_links):
    """Take the failed links down in the running Mininet network.

    Raises if one of them is still up afterwards, because the run would then
    measure the intact network twice.
    """
    names = mininet_names(topology)
    failed = {frozenset((names[u], names[v])) for u, v in failed_links}
    for u, v in failed_links:
        net.configLinkStatus(names[u], names[v], "down")
    down = {
        frozenset((link.intf1.node.name, link.intf2.node.name))
        for link in net.links
        if not link_is_up(link)
    }
    if not failed <= down:
        raise RuntimeError(
            f"{len(failed - down)} of the {len(failed)} failed links are "
            "still up in Mininet"
        )


def _rate(flow):
    return 0.0 if flow["flow_failed"] else float(flow["server_received_rate"] or 0.0)


SUMMARY_COLUMNS = (
    "experiment_index",
    "experiment",
    "active_fraction",
    "phase",
    "flow_count",
    "failed_flow_count",
    "sent_mbps",
    "delivered_mbps",
    "packet_loss_percent",
    "packet_loss_change",
    "minimum_flow_rate_fraction",
    "oversubscription_ratio",
)


def _totals(result):
    """Return one experiment's traffic totals in one phase.

    The result is a list with one entry per active fraction of the load
    sweep, and a single entry for the UDP per-flow probe, which has no active
    fractions. `packet_loss_percent` is the share of the sent traffic that
    was not delivered. For the load sweep, `minimum_flow_rate_fraction` is the
    delivered share of the worst pair of ToRs and `oversubscription_ratio` is
    one divided by it, both as the sweep reports them. Only the probe and the
    load sweep have totals; any other experiment returns nothing.
    """
    if "flows" in result:
        measured = [flow for flow in result["flows"] if not flow["flow_failed"]]
        entries = [
            {
                "active_fraction": None,
                "flow_count": len(result["flows"]),
                "failed_flow_count": len(result["flows"]) - len(measured),
                "sent_mbps": sum(
                    float(flow["client_reported_rate"] or 0.0) for flow in measured
                ),
                "delivered_mbps": sum(_rate(flow) for flow in measured),
            }
        ]
    else:
        entries = [
            {
                key: row[key]
                for key in (
                    "active_fraction",
                    "flow_count",
                    "failed_flow_count",
                    "sent_mbps",
                    "delivered_mbps",
                    "minimum_flow_rate_fraction",
                    "oversubscription_ratio",
                )
            }
            for row in result.get("measurements", [])
        ]
    for entry in entries:
        sent = entry["sent_mbps"]
        entry["packet_loss_percent"] = (
            100 * (1 - entry["delivered_mbps"] / sent) if sent else None
        )
    return entries


def summarize(phase_results, csv_path):
    """Write each experiment's traffic totals in every phase to a CSV file.

    `phase_results` maps each phase name to that phase's experiment results.
    Each row holds the totals of one experiment in one phase.
    `packet_loss_change` is the packet loss in that phase minus the packet
    loss in the intact phase, in percentage points. The load sweep gets one
    row per active fraction; a rerouted row is compared with the intact row of
    the same position and takes its `active_fraction`, because the sweep
    counts that fraction over fewer ToRs once a failed switch has taken its
    hosts with it. Returns the rows.
    """
    rows = []
    for index, intact_result in enumerate(phase_results["intact"]):
        intact = _totals(intact_result)
        for phase in PHASES:
            totals = _totals(phase_results[phase][index])
            for position, values in enumerate(totals):
                before = intact[position] if len(totals) == len(intact) else None
                loss = values["packet_loss_percent"]
                row = {
                    "experiment_index": index + 1,
                    "experiment": intact_result["name"],
                    "phase": phase,
                    **values,
                    "packet_loss_change": None,
                }
                if before is not None:
                    row["active_fraction"] = before["active_fraction"]
                    if None not in (loss, before["packet_loss_percent"]):
                        row["packet_loss_change"] = loss - before["packet_loss_percent"]
                rows.append(row)
    with open(csv_path, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=SUMMARY_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return rows
