"""Waiting for empty link queues between measurements (no root, no Mininet).

Run from the repo root:
    python3 -m unittest tests/test_queues.py -v
"""

import tempfile
import unittest
from unittest.mock import patch

import run_experiment as rx
from experiments import load_sweep, queues
from topologies import leaf_spine
from traffic.matching import build_traffic as build_matching_traffic

# The shape of `tc -s qdisc show` on the test VM (iproute2 5.15).
TC_OUTPUT = """\
qdisc noqueue 0: dev lo root refcnt 2
 Sent 0 bytes 0 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 0b 0p requeues 0
qdisc fq_codel 0: dev ens18 root refcnt 2 limit 10240p flows 1024
 Sent 426744228 bytes 1239776 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 3028b 2p requeues 0
qdisc htb 5: dev s1-eth1 root refcnt 2 r2q 10 default 0x1
 Sent 1000 bytes 10 pkt (dropped 4, overlimits 9 requeues 0)
 backlog 105140b 70p requeues 0
qdisc netem 10: dev s1-eth1 parent 5:1 limit 1000 delay 1ms
 Sent 1000 bytes 10 pkt (dropped 4, overlimits 0 requeues 0)
 backlog 103638b 69p requeues 0
qdisc htb 5: dev s12-eth3 root refcnt 2 r2q 10 default 0x1
 Sent 1000 bytes 10 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 0b 0p requeues 0
qdisc htb 5: dev h7-eth0 root refcnt 2 r2q 10 default 0x1
 Sent 1000 bytes 10 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 1Kb 5p requeues 0
"""


class FakeHost:
    def __init__(self, outputs):
        self.outputs = list(outputs)

    def cmd(self, command):
        return self.outputs.pop(0)


class FakeNet:
    def __init__(self, *hosts):
        self.hosts = list(hosts)


def tc(device, packets):
    return (
        f"qdisc htb 5: dev {device} root refcnt 2\n"
        f" backlog 0b {packets}p requeues 0\n"
    )


class QueuedPacketsTests(unittest.TestCase):
    def test_counts_each_mininet_interface_once(self):
        # s1-eth1 reports the same packets in two disciplines (70 and 69),
        # h7-eth0 has 5, and ens18 is not part of the network.
        self.assertEqual(queues.queued_packets(TC_OUTPUT), 75)

    def test_empty_queues(self):
        self.assertEqual(queues.queued_packets(tc("s1-eth1", 0)), 0)
        self.assertEqual(queues.queued_packets(""), 0)


class WaitUntilEmptyTests(unittest.TestCase):
    def wait(self, switch_packets, host_outputs, **options):
        net = FakeNet(FakeHost(host_outputs))
        with patch.object(
            queues, "_switch_packets", side_effect=switch_packets
        ), patch.object(queues.time, "sleep") as sleep:
            waited, left = queues.wait_until_empty(net, **options)
        return waited, left, sleep.call_count, net

    def test_returns_at_once_when_nothing_is_queued(self):
        _, left, sleeps, _ = self.wait([0], [tc("h1-eth0", 0)])
        self.assertEqual((left, sleeps), (0, 0))

    def test_waits_for_the_switches_and_then_the_hosts(self):
        # Switches: 9 packets, then empty. Host: 4 packets, then empty.
        _, left, sleeps, net = self.wait(
            [9, 0, 0], [tc("h1-eth0", 4), tc("h1-eth0", 0)]
        )
        self.assertEqual((left, sleeps), (0, 2))
        # The host was not asked while the switches still had packets.
        self.assertEqual(net.hosts[0].outputs, [])

    def test_gives_up_after_the_timeout_and_reports_what_is_left(self):
        _, left, _, _ = self.wait([7], [], timeout_seconds=0)
        self.assertEqual(left, 7)


class LoadSweepTests(unittest.TestCase):
    def run_sweep(self, **options):
        topology = leaf_spine.build_topology(leaves=4, spines=1, hosts_per_leaf=1)
        hosts = sorted(
            node
            for node, attributes in topology.nodes(data=True)
            if attributes.get("type") == "host"
        )
        host_names = {host: f"h{index}" for index, host in enumerate(hosts, 1)}
        with tempfile.TemporaryDirectory() as output_dir, patch.object(
            load_sweep.iperf,
            "measure_idle",
            side_effect=lambda _net, flows, _names: {
                flow_id: {"avg_rtt_ms": 1.0} for flow_id in flows
            },
        ), patch.object(
            load_sweep.iperf,
            "run_flows_concurrently",
            side_effect=lambda _net, flows, _names, _duration, _log, idle: {
                flow_id: (demand, demand, idle[flow_id], {"avg_rtt_ms": 2.0}, None)
                for flow_id, (_, _, demand) in flows.items()
            },
        ), patch.object(
            load_sweep.queues, "wait_until_empty", return_value=(1.25, 0)
        ) as wait:
            result = load_sweep.run(
                object(),
                None,
                host_names,
                topology,
                duration_seconds=1,
                active_fractions=[0.5, 1.0],
                matrix_repetitions=1,
                traffic_name="Matching host pairs",
                traffic_builder=build_matching_traffic,
                traffic_parameters={"demand_mbps": 1.0, "seed": 1},
                output_dir=output_dir,
                **options,
            )
        return result, wait.call_count

    def test_waits_before_every_measurement_when_asked(self):
        result, waits = self.run_sweep(wait_for_empty_queues=True)
        self.assertEqual(waits, 2)
        self.assertEqual(
            result["queue_waits"],
            [
                {"active_fraction": 0.5, "repetition": 1, "seconds": 1.25, "packets_left": 0},
                {"active_fraction": 1.0, "repetition": 1, "seconds": 1.25, "packets_left": 0},
            ],
        )

    def test_does_not_wait_by_default(self):
        result, waits = self.run_sweep()
        self.assertEqual(waits, 0)
        self.assertNotIn("queue_waits", result)


class ConfigTests(unittest.TestCase):
    def config(self, **experiment):
        return {"experiments": [{"name": "Load sweep", **experiment}]}

    def test_default_is_off_and_the_value_must_be_a_boolean(self):
        parameters = rx.normalize_run_config(self.config(), "test")[
            "experiments"
        ][0]["parameters"]
        self.assertIs(parameters["wait_for_empty_queues"], False)
        with self.assertRaisesRegex(ValueError, "wait_for_empty_queues"):
            rx.normalize_run_config(
                self.config(wait_for_empty_queues="yes"), "test"
            )


if __name__ == "__main__":
    unittest.main()
