"""Measure ECMP hash polarization in our Mininet/OVS setup (needs root).

Builds the radix-16, 48-ToR fat tree with the runner's normal "ECMP shortest
path" routing, sends many small UDP flows (random source ports) from pod 1
hosts to pod 2..4 hosts, and counts packets on each aggregation switch's
spine-facing ports and each ToR's uplinks.

  Phase A: groups as the runner installs them (OVS default selection method,
           dp_hash with basis 0 on every switch).
  Phase B: the same groups re-installed over OpenFlow 1.5 with
           selection_method=dp_hash and a different selection_method_param
           (hash basis) per switch.

If polarization is real, in phase A every aggregation switch sends nearly
all its spine traffic on ONE of its 4 spine links; in phase B about 25% each.
Changes nothing in the repo's routing code. About 3-5 minutes:

    sudo /home/rng/mininet-env/bin/python extra_scripts/check_hash_polarization.py
"""

import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_experiment as rx  # noqa: E402
from mininet.net import Mininet  # noqa: E402

from topologies import generalized_fat_tree as ft  # noqa: E402

RADIX, TORS = 16, 48
PORTS_PER_HOST = 32      # flows per sending host (different source ports)
PACKETS_PER_FLOW = 20

SENDER = r"""
import socket, sys, random
dst, n_ports, n_pkts, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
rnd = random.Random(seed)
for _ in range(n_ports):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("", rnd.randint(20000, 60000)))
    for _ in range(n_pkts):
        s.sendto(b"x" * 200, (dst, 9))
    s.close()
"""


def tx_by_port(switch):
    # switch.cmd runs in a pty, where ovs-ofctl prints port NAMES by default.
    out = switch.cmd(
        f"ovs-ofctl -O OpenFlow13 --no-names dump-ports {switch.name}")
    counts = {}
    for match in re.finditer(r"port\s+\"?(\d+)\"?:.*?tx pkts=(\d+)", out, re.S):
        counts[int(match.group(1))] = int(match.group(2))
    if not counts:
        raise RuntimeError(f"{switch.name}: no ports parsed from:\n{out}")
    return counts


def send_traffic(net, pairs, seed):
    procs = []
    for index, (src, dst) in enumerate(pairs):
        procs.append(src.popen(
            [sys.executable, "-c", SENDER, dst.IP(), str(PORTS_PER_HOST),
             str(PACKETS_PER_FLOW), str(seed * 100000 + index)]
        ))
    for proc in procs:
        proc.wait()
    time.sleep(1)


def report(label, shares, kind, fair):
    picked = {k: v for k, v in shares.items() if k.startswith(kind)}
    if not picked:
        print(f"  {label} {kind}: no traffic seen")
        return
    busiest = [share for share, _ in picked.values()]
    print(f"  {label} {kind} ({len(picked)} switches): busiest uplink carries "
          f"{min(busiest):.0%}-{max(busiest):.0%} of the switch's uplink "
          f"traffic (even split = {fair:.0%})")
    example = next(iter(picked.items()))
    print(f"    e.g. {example[0]}: packets per uplink {example[1][1]}")


def reseed_groups(net, switches):
    for index, switch in enumerate(switches, start=1):
        switch.cmd(f"ovs-vsctl set bridge {switch.name} "
                   "protocols=OpenFlow13,OpenFlow14,OpenFlow15")
        dump = switch.cmd(f"ovs-ofctl -O OpenFlow15 --no-names dump-groups {switch.name}")
        basis = (index * 2654435761) % (2 ** 32)
        for line in dump.splitlines():
            line = line.strip()
            if not line.startswith("group_id="):
                continue
            new = line.replace(
                "type=select,",
                f"type=select,selection_method=dp_hash,"
                f"selection_method_param={basis},", 1)
            switch.cmd(f"ovs-ofctl -O OpenFlow15 mod-group {switch.name} '{new}'")
        check = switch.cmd(f"ovs-ofctl -O OpenFlow15 --no-names dump-groups {switch.name}")
        if "selection_method_param" not in check:
            raise RuntimeError(f"{switch.name}: per-switch basis not applied")


def main():
    topology = ft.build_topology(radix=RADIX, tors=TORS, host_link_mbps=10,
                                 buffer_packets=1000)
    rx.cleanup_mininet()
    net = Mininet(topo=rx.to_mininet_topology(topology), link=rx._QuietTCLink,
                  switch=rx.BatchedOVSSwitch, controller=None, build=False)
    net.build()
    net.start()
    try:
        rx.configure_routing("ECMP shortest path", net, {})
        graph = {}
        for link in net.links:
            a, b = link.intf1, link.intf2
            graph.setdefault(a.node.name, {})[b.node.name] = a.node.ports[a]
            graph.setdefault(b.node.name, {})[a.node.name] = b.node.ports[b]
        # Map Mininet switch names to roles via their neighbours.
        hosts = {h.name for h in net.hosts}
        switches = [s for s in net.switches]
        tor_names = [s.name for s in switches
                     if any(n in hosts for n in graph[s.name])]
        agg_names = [s.name for s in switches if s.name not in tor_names and
                     any(n in tor_names for n in graph[s.name])]
        spine_names = [s.name for s in switches
                       if s.name not in tor_names and s.name not in agg_names]
        uplinks = {}
        for name in tor_names:
            uplinks["tor:" + name] = [p for n, p in graph[name].items()
                                      if n in agg_names]
        for name in agg_names:
            uplinks["agg:" + name] = [p for n, p in graph[name].items()
                                      if n in spine_names]
        # tx counters are per switch; keep a name map for net.get().
        by_key = {k: k.split(":", 1)[1] for k in uplinks}
        print(f"{len(tor_names)} ToRs, {len(agg_names)} aggregation, "
              f"{len(spine_names)} spines")

        # Pod of each ToR = its set of aggregation neighbours.
        pod_of = {t: frozenset(n for n in graph[t] if n in agg_names)
                  for t in tor_names}
        pods = sorted(set(pod_of.values()), key=sorted)
        host_tor = {h.name: next(n for n in graph[h.name] if n in tor_names)
                    for h in net.hosts}
        first_pod = [h for h in net.hosts if pod_of[host_tor[h.name]] == pods[0]]
        others = [h for h in net.hosts if pod_of[host_tor[h.name]] != pods[0]]
        rnd = random.Random(1)
        pairs = [(h, rnd.choice(others)) for h in first_pod]

        def run(label, seed):
            before = {k: tx_by_port(net.get(by_key[k])) for k in uplinks}
            send_traffic(net, pairs, seed)
            after = {k: tx_by_port(net.get(by_key[k])) for k in uplinks}
            shares = {}
            for k, ports in uplinks.items():
                sent = [after[k].get(p, 0) - before[k].get(p, 0) for p in ports]
                if sum(sent) > 50:
                    shares[k] = (max(sent) / sum(sent), sent)
            report(label, shares, "tor:", 1 / 8)
            report(label, shares, "agg:", 1 / 4)

        print(f"Sending {len(pairs)} hosts x {PORTS_PER_HOST} flows x "
              f"{PACKETS_PER_FLOW} packets from pod 1 to other pods")
        print("Phase A: groups as the runner installs them")
        run("A", 1)
        print("Phase B: per-switch hash basis (OpenFlow 1.5)")
        reseed_groups(net, switches)
        run("B", 2)
    finally:
        net.stop()


class _Tee:
    """Print to the terminal and to ~/rng-oversubscription/polarization-check.txt."""

    def __init__(self, path):
        self.file = open(path, "w")
        self.stdout = sys.stdout

    def write(self, text):
        self.stdout.write(text)
        self.file.write(text)
        self.file.flush()

    def flush(self):
        self.stdout.flush()


if __name__ == "__main__":
    sys.stdout = _Tee("/home/rng/rng-oversubscription/polarization-check.txt")
    main()
