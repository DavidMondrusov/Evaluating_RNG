"""Three-tier Azure Clos: Tier0/Tier1/Tier2 fabric split into podsets.

Structure follows what Microsoft publishes about its datacenter network:

- Microsoft Learn, "Azure network architecture"
  (learn.microsoft.com/en-us/azure/security/fundamentals/infrastructure-network):
  the datacenter network is "a modified version of a Clos network", built from
  commodity L3 switches, with "all paths between different tiers ... active"
  under ECMP. Its diagram names the tiers Rack/Tier0 (ToR), Row/Tier1
  (aggregation) and Data center/Tier2 (spine).
- Guo et al., "RDMA over Commodity Ethernet at Scale", SIGCOMM 2016: the
  evaluated fabric is two podsets of 500+ servers, ToR-to-NIC 40 Gb/s, 5 Tb/s
  of capacity between the podsets (125 links) against 20 Tb/s of server
  capacity per podset, i.e. roughly 4:1 at that cut, with ECMP as the
  measured bottleneck.

Microsoft does not publish switch radix or the per-tier port split, so neither
is an input: ports per switch fall out of the counts below. Every link has the
same capacity, so oversubscription comes from port counts.

  podsets            fabrics joined spine-to-spine (>= 2)
  pods_per_podset    pods per podset; a pod owns tors_per_pod ToRs
  tors_per_pod       ToRs per pod
  servers_per_tor    servers per ToR
  tier1_per_pod      Tier1 switches per pod, i.e. ToR uplinks
  spines_per_podset  Tier2 switches per podset, i.e. Tier1 uplinks
  inter_podset_links links from each spine to the next podset's spines

Ports used: ToR = servers_per_tor + tier1_per_pod, Tier1 = tors_per_pod +
spines_per_podset, Tier2 = pods_per_podset * tier1_per_pod + cross links.
Ratios: ToR tier = servers_per_tor / tier1_per_pod, Tier1 tier = tors_per_pod /
spines_per_podset, podset cut = (pods_per_podset * tors_per_pod *
servers_per_tor) / (spines_per_podset * inter_podset_links).

The default is a small instance of that structure (16 ToRs, 32 servers, 1:1 at
each tier, 4:1 across the podsets). The published scale - 2 podsets x 3 pods x
24 ToRs x 8 servers, 24 spines per podset and 5 links per spine - is a config
preset: 1152 servers, 1392 nodes, 3576 links, ~4.8:1 at the cut.
"""

import math

import fnss


DEFAULT_PARAMETERS = {
    "podsets": 2,
    "pods_per_podset": 2,
    "tors_per_pod": 4,
    "servers_per_tor": 2,
    "tier1_per_pod": 2,
    "spines_per_podset": 4,
    "inter_podset_links": 1,
    "host_link_mbps": 10,
    "delay_ms": 0.05,
    "buffer_packets": 1000,
    "host_mode": "server",
}

COUNT_PARAMETERS = (
    "podsets",
    "pods_per_podset",
    "tors_per_pod",
    "servers_per_tor",
    "tier1_per_pod",
    "spines_per_podset",
    "inter_podset_links",
)


def validate_parameters(parameters):
    for name in COUNT_PARAMETERS:
        value = parameters[name]
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"{name} must be a positive integer")
    if parameters["podsets"] < 2:
        raise ValueError("podsets must be at least 2")
    if (
        parameters["inter_podset_links"]
        > parameters["spines_per_podset"]
    ):
        raise ValueError(
            "inter_podset_links must not exceed spines_per_podset "
            "(each spine reaches a different spine in the next podset)"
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
    if parameters["host_mode"] not in ("server", "stub"):
        raise ValueError("host_mode must be 'server' or 'stub'")


def build_topology(
    podsets=2,
    pods_per_podset=2,
    tors_per_pod=4,
    servers_per_tor=2,
    tier1_per_pod=2,
    spines_per_podset=4,
    inter_podset_links=1,
    host_link_mbps=10,
    delay_ms=0.05,
    buffer_packets=1000,
    host_mode="server",
):
    """Build the Tier0/Tier1/Tier2 podset Clos for the given counts."""
    validate_parameters(
        {
            "podsets": podsets,
            "pods_per_podset": pods_per_podset,
            "tors_per_pod": tors_per_pod,
            "servers_per_tor": servers_per_tor,
            "tier1_per_pod": tier1_per_pod,
            "spines_per_podset": spines_per_podset,
            "inter_podset_links": inter_podset_links,
            "host_link_mbps": host_link_mbps,
            "delay_ms": delay_ms,
            "buffer_packets": buffer_packets,
            "host_mode": host_mode,
        }
    )

    topology = fnss.Topology()
    host_index = 0
    tor_index = 0
    tier1_index = 0
    spine_index = 0
    spines_by_podset = []
    for podset in range(podsets):
        spine_names = []
        for _ in range(spines_per_podset):
            spine_index += 1
            spine = f"spine{spine_index}"
            topology.add_node(spine, type="switch", layer="core")
            spine_names.append(spine)
        spines_by_podset.append(spine_names)
        for pod in range(pods_per_podset):
            tier1_names = []
            for _ in range(tier1_per_pod):
                tier1_index += 1
                tier1 = f"tier1_{tier1_index}"
                topology.add_node(
                    tier1, type="switch", layer="aggregation"
                )
                tier1_names.append(tier1)
            for _ in range(tors_per_pod):
                tor_index += 1
                tor = f"tor{tor_index}"
                topology.add_node(tor, type="switch", layer="edge")
                host_count = 1 if host_mode == "stub" else servers_per_tor
                for _ in range(host_count):
                    host_index += 1
                    host = f"host{host_index}"
                    topology.add_node(host, type="host", layer="leaf")
                    topology.add_edge(tor, host, type="edge_leaf")
                for tier1 in tier1_names:
                    topology.add_edge(
                        tor, tier1, type="aggregation_edge"
                    )
            for tier1 in tier1_names:
                for spine in spine_names:
                    topology.add_edge(
                        tier1, spine, type="core_aggregation"
                    )

    for podset in range(podsets - 1):
        left = spines_by_podset[podset]
        right = spines_by_podset[podset + 1]
        for index, spine in enumerate(left):
            for offset in range(inter_podset_links):
                topology.add_edge(
                    spine,
                    right[(index + offset) % len(right)],
                    type="podset_link",
                )

    expected_edges = (
        (1 if host_mode == "stub" else servers_per_tor)
        * tors_per_pod
        * pods_per_podset
        * podsets
        + tors_per_pod
        * tier1_per_pod
        * pods_per_podset
        * podsets
        + tier1_per_pod
        * spines_per_podset
        * pods_per_podset
        * podsets
        + len(spines_by_podset[0]) * inter_podset_links * (podsets - 1)
    )
    if topology.number_of_edges() != expected_edges:
        raise ValueError(
            f"wiring collapsed {expected_edges - topology.number_of_edges()} "
            "links; check the podset cross-link count"
        )

    fnss.set_capacities_constant(topology, host_link_mbps, "Mbps")
    if host_mode == "stub":
        for _, _, attributes in topology.edges(data=True):
            if attributes["type"] == "edge_leaf":
                attributes["capacity"] = servers_per_tor * host_link_mbps
    fnss.set_delays_constant(topology, delay_ms, "ms")
    fnss.set_buffer_sizes_constant(topology, buffer_packets, "packets")
    topology.graph["hosts_per_leaf"] = servers_per_tor
    topology.graph["host_link_mbps"] = float(host_link_mbps)
    topology.graph["host_mode"] = host_mode
    topology.graph["podset_oversubscription"] = (
        pods_per_podset
        * tors_per_pod
        * servers_per_tor
        / (spines_per_podset * inter_podset_links)
    )
    return topology
