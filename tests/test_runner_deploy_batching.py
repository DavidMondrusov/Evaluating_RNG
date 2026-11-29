"""Guard the runner's large-fabric deploy wiring (no root, no Mininet).

run_experiment.py must build and start the network with the batched pieces
from tc_batch.py and mininet_batch.py, and tear it down with stop_network.
This wiring was lost once in a merge (f22e95d) while the modules and their
own tests stayed green, so these tests check the runner itself.

Run from the repo root:
    python3 -m unittest tests/test_runner_deploy_batching.py -v
"""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import run_experiment as rx
import tc_batch
from mininet_batch import BatchedOVSSwitch
from tc_batch import BatchedTCIntf, batched_tc


class StopAfterDeploy(Exception):
    pass


class FakeNet:
    def __init__(self, events):
        self.events = events
        self.switches = []
        self.hosts = []

    def build(self):
        self.events.append(("build", tc_batch._state is not None))

    def start(self):
        self.events.append(("start", tc_batch._state is not None))


def network_config():
    return rx.normalize_run_config(
        {
            "topology": {"name": "Clos fat-tree", "parameters": {"radix": 4, "tors": 12}},
            "routing": {"name": "ECMP shortest path"},
            "traffic": {
                "name": "Uniform random host pairs",
                "flow_count": 1,
                "demand_mbps": 1.0,
                "seed": 1,
            },
            "experiments": [
                {"name": "UDP per-flow probe", "duration_seconds": 1}
            ],
        },
        "test",
    )


class RunnerDeployWiringTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.mininet_kwargs = {}
        results = tempfile.TemporaryDirectory()
        self.addCleanup(results.cleanup)

        def fake_mininet(**kwargs):
            self.mininet_kwargs = kwargs
            self.events.append(("construct", tc_batch._state is not None))
            return FakeNet(self.events)

        def fake_stop(net):
            self.events.append(("stop_network", True))
            return {"offline": False}

        def fake_flush():
            self.events.append(("flush", tc_batch._state is not None))
            tc_batch._state.lines.clear()

        def stop_at_routing(*args, **kwargs):
            raise StopAfterDeploy()

        for target, replacement in (
            ("Mininet", fake_mininet),
            ("stop_network", fake_stop),
            ("flush_tc", fake_flush),
            ("cleanup_mininet", lambda: None),
            ("configure_routing", stop_at_routing),
        ):
            patcher = mock.patch.object(rx, target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        for patcher in (
            mock.patch.object(rx.os, "geteuid", return_value=0),
            mock.patch.object(rx, "RESULTS_ROOT", Path(results.name)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        with redirect_stdout(io.StringIO()):
            with self.assertRaises(StopAfterDeploy):
                rx.run_experiment(network_config())

    def test_switches_start_in_one_batch(self):
        self.assertIs(self.mininet_kwargs["switch"], BatchedOVSSwitch)

    def test_links_use_batched_tc_interfaces(self):
        link = self.mininet_kwargs["link"]
        self.assertTrue(issubclass(link, rx._QuietTCLink))
        self.assertTrue(issubclass(rx._QuietTCIntf, BatchedTCIntf))

    def test_build_and_start_run_inside_batched_tc_and_are_flushed(self):
        names = [name for name, _ in self.events]
        self.assertEqual(
            names,
            ["construct", "build", "flush", "start", "flush", "stop_network"],
        )
        inside = dict(
            (name, active) for name, active in self.events if name != "stop_network"
        )
        self.assertTrue(all(inside.values()))

    def test_teardown_uses_stop_network(self):
        self.assertIn(("stop_network", True), self.events)


class QuietIntfBatchingTests(unittest.TestCase):
    """The r2q tweak of _QuietTCIntf must survive batching."""

    def make_intf(self):
        intf = rx._QuietTCIntf.__new__(rx._QuietTCIntf)
        intf.name = "s1-eth1"
        intf.node = mock.Mock(inNamespace=False, name="s1")
        intf.node.name = "s1"
        return intf

    def test_queued_htb_command_keeps_r2q(self):
        intf = self.make_intf()
        commands, _ = intf.bwCmds(bw=10)
        with batched_tc():
            for command in commands:
                intf.tc(command)
            queued = list(tc_batch._state.lines)
            tc_batch._state.lines.clear()
        self.assertTrue(any("htb default 1 r2q 12" in line for line in queued))
        self.assertTrue(all("s1-eth1" in line for line in queued))


if __name__ == "__main__":
    unittest.main()
