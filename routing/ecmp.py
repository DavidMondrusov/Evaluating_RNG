"""Static ECMP over shortest paths: each switch hashes flows across all
neighbors one hop closer to the destination host's switch."""

import hashlib
import os
import shlex
import subprocess
import tempfile

import networkx
from mininet.node import OVSSwitch

from mininet_batch import link_is_up, static_arp


DEFAULT_PARAMETERS = {}
# Each switch's whole table (clear, groups, flows) is loaded as one atomic
# OpenFlow 1.4 bundle: ovs-vswitchd commits it in a single operation, whereas
# separate flow mods and separate ovs-ofctl calls each cost time that grows
# with the total number of ports (~1.1 s per switch over 4+ calls at 34k).
OFCTL_BUNDLE = "ovs-ofctl -O OpenFlow14 bundle"
PROTOCOLS = "OpenFlow13,OpenFlow14"
# Keeps one ovs-vsctl argument list far below ARG_MAX (~50 bytes per bridge).
BRIDGES_PER_TRANSACTION = 1000

# Optional routing parameter (ECMP and Spraypoint), off unless given.
# OVS select groups hash with dp_hash and hash basis 0 by default, so every
# switch computes the SAME hash. A switch after the first then picks a bucket
# that the earlier switch's pick already decided (hash polarization): in our
# fat tree every aggregation switch sent all spine traffic on one of its four
# spine links (extra_scripts/check_hash_polarization.py). Real switches seed
# their hash per switch; per_switch_hash=true does the same. It needs
# OpenFlow 1.5: OpenFlow 1.3/1.4 accept selection_method but silently drop it,
# so configure() reads every group back and fails if a seed is missing.
PER_SWITCH_HASH = "per_switch_hash"
OPTIONAL_PARAMETERS = (PER_SWITCH_HASH,)
PROTOCOLS_WITH_15 = "OpenFlow13,OpenFlow14,OpenFlow15"
OFCTL_BUNDLE_15 = "ovs-ofctl -O OpenFlow15 bundle"


def hash_basis(switch_name):
    """Deterministic, per-switch, non-zero 32-bit hash basis."""
    digest = hashlib.sha256(switch_name.encode()).digest()
    return int.from_bytes(digest[:4], "big") | 1


def seeded_group(spec, basis):
    """Make a select group hash each flow with the switch's own basis.

    The group hashes on the IP addresses and UDP ports, so a flow takes the
    same path in every run. With selection_method=dp_hash, the same flow took
    a different path in every run. TCP ports are not hashed, so all TCP flows
    between two hosts take the same path.
    """
    if "type=select," not in spec or "selection_method" in spec:
        return spec
    return spec.replace(
        "type=select,",
        f"type=select,selection_method=hash,selection_method_param={basis},"
        "fields(ip_src,ip_dst,udp_src,udp_dst),",
        1,
    )


def check_seeded(switch):
    """Raise unless every select group on the switch carries its basis."""
    dump = _run(
        switch, f"ovs-ofctl -O OpenFlow15 --no-names dump-groups {switch.name}"
    )
    groups = [line for line in dump.splitlines() if "type=select" in line]
    missing = [g for g in groups if "selection_method_param=" not in g]
    if missing:
        raise RuntimeError(
            f"{switch.name}: {len(missing)} of {len(groups)} select groups "
            "lack the per-switch hash basis"
        )
    return len(groups)


def controller_class():
    return None


def _run(switch, command):
    output = switch.cmd(f"{command}; echo __rc=$?")
    body, _, status = output.rpartition("__rc=")
    if status.strip() != "0":
        raise RuntimeError(f"{switch.name}: {body.strip()}")
    return body


def _configure_bridges(bridges, run=subprocess.run, protocols=PROTOCOLS):
    """Set OpenFlow 1.3+1.4, secure fail mode and no controller on every bridge.

    Each ovs-vsctl transaction makes ovs-vswitchd reconfigure all bridges and
    ports before it returns, so one transaction per setting per switch costs
    O(switches * ports). Chaining every bridge into as few transactions as
    possible makes this a single reconfiguration. Runs ovs-vsctl directly
    (argument list, no shell): Mininet node shells use a pty, which is not
    safe for very long command lines.
    """
    for start in range(0, len(bridges), BRIDGES_PER_TRANSACTION):
        args = ["ovs-vsctl"]
        for bridge in bridges[start:start + BRIDGES_PER_TRANSACTION]:
            args += [
                "--", "set", "bridge", bridge, f"protocols={protocols}",
                "--", "set-fail-mode", bridge, "secure",
                "--", "del-controller", bridge,
            ]
        result = run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"ovs-vsctl failed configuring bridges: {result.stdout.strip()}"
            )


def bundle_lines(groups, flows, basis=None):
    """Lines of an ``ovs-ofctl bundle`` file that replace a switch's tables.

    groups: {tuple of output ports: group id}; flows: flow specs (match and
    actions). Existing flows and groups are cleared first, then a priority 0
    drop, the select groups and the flows that reference them are added, all
    in order, in one transaction. With a basis, select groups get that
    per-switch hash basis (load the file with OFCTL_BUNDLE_15).
    """
    lines = [
        "flow delete",
        "group delete group_id=all",
        "flow add priority=0,actions=drop",
    ]
    for out, group_id in groups.items():
        buckets = ",".join(f"bucket=actions=output:{p}" for p in out)
        spec = f"group_id={group_id},type=select,{buckets}"
        if basis is not None:
            spec = seeded_group(spec, basis)
        lines.append(f"group add {spec}")
    lines += [f"flow add {flow}" for flow in flows]
    return lines


def configure(net, parameters):
    graph = networkx.Graph()
    ports = {}  # (node, neighbor) -> OpenFlow port on node
    for link in net.links:
        if not link_is_up(link):  # failed links carry no routes
            continue
        a, b = link.intf1, link.intf2
        graph.add_edge(a.node.name, b.node.name)
        ports[a.node.name, b.node.name] = a.node.ports[a]
        ports[b.node.name, a.node.name] = b.node.ports[b]
    switches = [s for s in net.switches if isinstance(s, OVSSwitch)]
    fabric = graph.subgraph(s.name for s in switches)

    flows = {s.name: [] for s in switches}
    groups = {s.name: {} for s in switches}  # port tuple -> group id

    seeded = bool(parameters.get(PER_SWITCH_HASH))
    _configure_bridges(
        [switch.name for switch in switches],
        protocols=PROTOCOLS_WITH_15 if seeded else PROTOCOLS,
    )

    for host in net.hosts:
        # A host whose only link is down (for example, because its switch
        # failed) cannot be reached, so no switch gets a route to it.
        if host.name not in graph:
            continue
        (edge,) = [n for n in graph.neighbors(host.name) if n in fabric]
        distance = networkx.single_source_shortest_path_length(fabric, edge)
        for switch in fabric:
            if switch not in distance:
                continue
            if switch == edge:
                out = [ports[edge, host.name]]
            else:
                out = sorted(
                    ports[switch, n] for n in fabric.neighbors(switch)
                    if distance.get(n) == distance[switch] - 1
                )
            if not out:
                raise ValueError(
                    f"No shortest-path next hop from switch {switch!r} "
                    f"to host {host.name!r}"
                )
            if len(out) == 1:
                action = f"output:{out[0]}"
            else:
                group_id = groups[switch].setdefault(
                    tuple(out), len(groups[switch]) + 1
                )
                action = f"group:{group_id}"
            flows[switch].append(
                f"priority=100,ip,nw_dst={shlex.quote(host.IP())},"
                f"actions={action}"
            )

    for switch in switches:
        fd, path = tempfile.mkstemp()
        try:
            with os.fdopen(fd, "w") as bundle_file:
                bundle_file.write(
                    "\n".join(
                        bundle_lines(
                            groups[switch.name],
                            flows[switch.name],
                            hash_basis(switch.name) if seeded else None,
                        )
                    ) + "\n"
                )
            _run(
                switch,
                f"{OFCTL_BUNDLE_15 if seeded else OFCTL_BUNDLE} "
                f"{shlex.quote(switch.name)} {shlex.quote(path)}",
            )
        finally:
            os.unlink(path)
        if seeded:
            check_seeded(switch)
    static_arp(net)
    extra = {PER_SWITCH_HASH: True} if seeded else {}
    return {
        **extra,
        "deployed": True,
        "deployment_mode": "ecmp",
        "switch_count": len(switches),
        "flow_count": sum(len(f) for f in flows.values()),
        "group_count": sum(
            len(groups_by_ports) for groups_by_ports in groups.values()
        ),
    }
