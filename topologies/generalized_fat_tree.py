"""Three-tier generalized fat tree using the RNG paper's port split.

Same structure as the fat tree the paper evaluates against (Bernardi et al.,
"RNG: Flat Datacenter Networks at Scale", section 9.3): one uniform switch
radix, ToRs that are not oversubscribed (radix/2 server ports, radix/2
uplinks), a 3:1 aggregation tier (3*radix/4 ToR-facing ports, radix/4
spine-facing), and spines that only face aggregation switches.

The paper does not publish the radix; radix=128 with tors=960 reproduces the
instance it describes: 61.4K servers over 960 ToRs, 1,760 switches against
RNG's 960 routers (45.5% fewer), ToR 64/64, aggregation 96/32, spine 128/0.

Every link has the same capacity, so oversubscription comes from port counts
alone. The k-ary fat tree this replaced was forced by FNSS to split every tier
k/2 ports down and k/2 up, so 3:1 had to be faked by shrinking the
aggregation-uplink rate. This builder is registered as "Clos fat-tree".

Sizes are pods of 3*radix/4 ToRs and radix/2 aggregation switches, so
tors = pods * 3*radix/4 with an even number of pods (2 <= pods <= radix).
    servers_per_tor = radix/2      aggregation = pods * radix/2
    hosts           = tors*radix/2 spines     = pods * radix/8
"""

import math

import fnss


DEFAULT_PARAMETERS = {
    "radix": 4,
    "tors": 12,
    "host_link_mbps": 10,
    "delay_ms": 1,
    "buffer_packets": 50,
}


def _pods(radix, tors):
    """Number of pods and whether tors is a whole number of them."""
    tors_per_pod = 3 * radix // 4
    return tors % tors_per_pod == 0, tors // tors_per_pod


def validate_parameters(parameters):
    radix = parameters["radix"]
    if not isinstance(radix, int) or isinstance(radix, bool):
        raise ValueError("radix must be a positive integer")
    if radix < 4 or radix % 4:
        raise ValueError("radix must be a multiple of 4 and at least 4")
    tors = parameters["tors"]
    if not isinstance(tors, int) or isinstance(tors, bool) or tors < 1:
        raise ValueError("tors must be a positive integer")
    whole, pods = _pods(radix, tors)
    if not whole or pods < 2 or pods % 2:
        raise ValueError(
            "tors must be an even number of pods of "
            f"{3 * radix // 4} ToRs for radix {radix}"
        )
    if pods > radix:
        raise ValueError(
            f"tors creates {pods} pods for radix {radix}; "
            "the number of pods must not exceed the radix"
        )
    for name in ("host_link_mbps", "delay_ms"):
        value = parameters[name]
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(value)
            or value <= 0
        ):
            raise ValueError(f"{name} must be a positive finite number")
    buffer_packets = parameters["buffer_packets"]
    if (
        not isinstance(buffer_packets, int)
        or isinstance(buffer_packets, bool)
        or buffer_packets < 1
    ):
        raise ValueError("buffer_packets must be a positive integer")


def build_topology(
    radix=4,
    tors=12,
    host_link_mbps=10,
    delay_ms=1,
    buffer_packets=50,
):
    """Build the paper-shaped fat tree for the given radix and ToR count."""
    validate_parameters(
        {
            "radix": radix,
            "tors": tors,
            "host_link_mbps": host_link_mbps,
            "delay_ms": delay_ms,
            "buffer_packets": buffer_packets,
        }
    )

    servers_per_tor = radix // 2
    to_r_uplinks = radix // 2
    aggregation_uplinks = radix // 4
    tors_per_pod = 3 * radix // 4
    _, pods = _pods(radix, tors)
    aggregation_count = pods * to_r_uplinks
    spine_count = aggregation_count * aggregation_uplinks // radix

    topology = fnss.Topology()
    host_index = 0
    for pod in range(pods):
        aggr_nodes = [
            f"agg{pod * to_r_uplinks + index + 1}"
            for index in range(to_r_uplinks)
        ]
        for aggregation in aggr_nodes:
            topology.add_node(
                aggregation, type="switch", layer="aggregation"
            )
        for tor_index in range(tors_per_pod):
            tor = f"tor{pod * tors_per_pod + tor_index + 1}"
            topology.add_node(tor, type="switch", layer="edge")
            for _ in range(servers_per_tor):
                host_index += 1
                host = f"host{host_index}"
                topology.add_node(host, type="host", layer="leaf")
                topology.add_edge(tor, host, type="edge_leaf")
            for aggregation in aggr_nodes:
                topology.add_edge(
                    tor, aggregation, type="aggregation_edge"
                )

    for spine in range(spine_count):
        topology.add_node(
            f"spine{spine + 1}", type="switch", layer="core"
        )
    for agg_index in range(aggregation_count):
        pod_index, agg_in_pod = divmod(agg_index, to_r_uplinks)
        spine_offset = pod_index * spine_count // pods
        for offset in range(aggregation_uplinks):
            spine = (
                spine_offset + agg_in_pod * aggregation_uplinks + offset
            ) % spine_count
            topology.add_edge(
                f"agg{agg_index + 1}",
                f"spine{spine + 1}",
                type="core_aggregation",
            )

    for node, attributes in topology.nodes(data=True):
        if attributes["type"] == "switch" and topology.degree(node) != radix:
            raise ValueError(
                f"switch {node!r} uses {topology.degree(node)} of "
                f"{radix} ports"
            )

    fnss.set_capacities_constant(topology, host_link_mbps, "Mbps")
    fnss.set_delays_constant(topology, delay_ms, "ms")
    fnss.set_buffer_sizes_constant(topology, buffer_packets, "packets")
    topology.graph["hosts_per_leaf"] = servers_per_tor
    topology.graph["host_link_mbps"] = float(host_link_mbps)
    topology.graph["host_mode"] = "server"
    return topology
