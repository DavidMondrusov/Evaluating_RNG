import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fnss

import failures
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extra_scripts"))
import summarize_failures  # noqa: E402
from experiments import load_sweep
from experiments.iperf import source_ports
from traffic import _support
from run_experiment import (
    TOPOLOGIES,
    TRAFFIC_MODELS,
    load_config,
    normalize_run_config,
)
from topologies import generalized_fat_tree


def switches(topology):
    return {n for n, a in topology.nodes(data=True) if a["type"] == "switch"}


def flow(flow_id, source, destination, rate, failed=False, sent=1.0):
    return {
        "flow_id": flow_id,
        "source_host": source,
        "destination_host": destination,
        "offered_mbps": 1.0,
        "client_reported_rate": 0.0 if failed else sent,
        "server_received_rate": rate,
        "flow_failed": failed,
    }


def run_config(topology, routing, failure, experiments=None):
    return normalize_run_config(
        {
            "topology": topology,
            "routing": {"name": routing},
            "experiments": experiments
            or [{"name": "UDP per-flow probe", "concurrent": True}],
            "failure": failure,
        },
        "test",
    )


class ChooseTests(unittest.TestCase):
    def setUp(self):
        self.topology = generalized_fat_tree.build_topology()

    def test_same_seed_same_failure(self):
        for mode in failures.MODES:
            self.assertEqual(
                failures.choose(self.topology, mode, 2, seed=5),
                failures.choose(self.topology, mode, 2, seed=5),
            )

    def test_seed_changes_failure(self):
        picks = {tuple(failures.choose(self.topology, "link", 1, seed)[1]) for seed in range(10)}
        self.assertGreater(len(picks), 1)

    def test_failed_switches_are_not_the_first_active_tors_of_the_same_seed(self):
        switches = failures._of_type(self.topology, "switch")
        for seed in range(1, 6):
            nodes, _ = failures.choose(self.topology, "node", 3, seed=seed)
            self.assertNotEqual(
                set(nodes), set(load_sweep._select_active_leaves(switches, 3, seed))
            )

    def test_node_mode_fails_every_link_of_the_switch(self):
        nodes, links = failures.choose(self.topology, "node", 1, seed=3)
        (node,) = nodes
        self.assertIn(node, switches(self.topology))
        self.assertEqual(len(links), self.topology.degree(node))
        self.assertTrue(all(node in link for link in links))

    def test_link_mode_fails_only_switch_links(self):
        nodes, links = failures.choose(self.topology, "link", 3, seed=3)
        self.assertEqual(nodes, [])
        self.assertEqual(len(links), 3)
        fabric = switches(self.topology)
        self.assertTrue(all(u in fabric and v in fabric for u, v in links))

    def test_count_larger_than_candidates_is_rejected(self):
        with self.assertRaises(ValueError):
            failures.choose(self.topology, "node", 1000, seed=1)

    def test_fraction_is_a_share_of_the_candidates(self):
        fabric = switches(self.topology)
        fabric_links = [
            (u, v) for u, v in self.topology.edges() if u in fabric and v in fabric
        ]
        _, links = failures.choose(self.topology, "link", fraction=0.25, seed=1)
        self.assertEqual(len(links), int(0.25 * len(fabric_links) + 0.5))
        nodes, _ = failures.choose(self.topology, "node", fraction=0.5, seed=1)
        self.assertEqual(len(nodes), int(0.5 * len(fabric) + 0.5))
        self.assertEqual(
            links, failures.choose(self.topology, "link", fraction=0.25, seed=1)[1]
        )

    def test_fraction_fails_at_least_one(self):
        _, links = failures.choose(self.topology, "link", fraction=0.0001, seed=1)
        self.assertEqual(len(links), 1)


class TopologyTests(unittest.TestCase):
    def setUp(self):
        self.topology = generalized_fat_tree.build_topology()

    def test_mininet_names_match_fnss(self):
        names = failures.mininet_names(self.topology)
        mininet_links = {
            frozenset(link)
            for link in fnss.to_mininet(self.topology, relabel_nodes=True).links()
        }
        for u, v in self.topology.edges():
            self.assertIn(frozenset((names[u], names[v])), mininet_links)

    def test_surviving_removes_failed_parts_and_lost_hosts(self):
        nodes, links = failures.choose(self.topology, "node", 1, seed=1)
        lost = failures.lost_hosts(self.topology, nodes)
        remaining = failures.surviving(self.topology, nodes, links)
        self.assertFalse(set(nodes) & set(remaining))
        self.assertFalse(lost & set(remaining))
        self.assertFalse(any(remaining.has_edge(u, v) for u, v in links))


class LostHostTests(unittest.TestCase):
    def test_every_pattern_keeps_its_flows_except_those_of_lost_hosts(self):
        topology = generalized_fat_tree.build_topology()
        leaves, hosts_by_leaf = _support.leaf_hosts(topology)
        capacities = _support.host_capacity(topology)
        lost = failures.lost_hosts(topology, [leaves[0]])
        failed = topology.copy()
        failed.graph["lost_hosts"] = lost
        for pattern in ("Matching host pairs", "Clique", "Hub"):
            _, matrix = load_sweep._traffic_for_active_leaves(
                topology,
                leaves,
                hosts_by_leaf,
                len(leaves) - len(leaves) % 2,
                1,
                TRAFFIC_MODELS[pattern]["builder"],
                {"demand_mbps": 1.0, "seed": 1},
            )
            before = _support.expand_leaf_flows(matrix, topology, hosts_by_leaf, capacities)
            after = _support.without_lost_hosts(before, failed)
            self.assertTrue(0 < len(after) < len(before), pattern)
            for flow_id, flow in before.items():
                touches_lost_host = flow[0] in lost or flow[1] in lost
                self.assertEqual(flow_id in after, not touches_lost_host, pattern)
            # The flows that stay keep their rate.
            self.assertTrue(all(after[flow_id] == before[flow_id] for flow_id in after))
            self.assertEqual(_support.without_lost_hosts(before, topology), before)


class ApplyTests(unittest.TestCase):
    class Net:
        def __init__(self, links):
            self.links = links
            self.taken_down = []

        def configLinkStatus(self, source, destination, status):
            self.taken_down.append((source, destination, status))

    @staticmethod
    def link(a, b):
        end = lambda name: SimpleNamespace(node=SimpleNamespace(name=name))
        return SimpleNamespace(intf1=end(a), intf2=end(b))

    def setUp(self):
        self.topology = generalized_fat_tree.build_topology()
        _, self.failed = failures.choose(self.topology, "link", 2, seed=1)
        names = failures.mininet_names(self.topology)
        self.links = [self.link(names[u], names[v]) for u, v in self.failed]

    def test_failed_links_are_taken_down(self):
        net = self.Net(self.links)
        with patch.object(failures, "link_is_up", return_value=False):
            failures.apply(net, self.topology, self.failed)
        self.assertEqual([status for _, _, status in net.taken_down], ["down", "down"])

    def test_a_link_that_stays_up_stops_the_run(self):
        net = self.Net(self.links)
        with patch.object(failures, "link_is_up", side_effect=[False, True]):
            with self.assertRaisesRegex(RuntimeError, "1 of the 2 failed links"):
                failures.apply(net, self.topology, self.failed)


class SourcePortTests(unittest.TestCase):
    def test_source_ports_depend_only_on_seed(self):
        ports = source_ports(range(1, 101), seed=7)
        self.assertEqual(ports, source_ports(range(1, 101), seed=7))
        self.assertNotEqual(ports, source_ports(range(1, 101), seed=8))
        self.assertEqual(len(set(ports.values())), 100)
        self.assertTrue(all(port < 32768 for port in ports.values()))


class SummarizeTests(unittest.TestCase):
    def test_a_run_is_measured_before_the_failure_and_after_rerouting(self):
        self.assertEqual(failures.PHASES, ("intact", "rerouted"))

    def summarize(self, phases):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "summary.csv"
            rows = failures.summarize(phases, path)
            written = list(csv.DictReader(path.open()))
        self.assertEqual(len(written), len(rows))
        return rows

    def probe(self, *flows):
        return [{"name": "UDP per-flow probe", "flows": list(flows)}]

    def test_a_failed_flow_counts_as_not_delivered(self):
        rows = self.summarize(
            {
                "intact": self.probe(flow(1, "h1", "h2", 1.0), flow(2, "h3", "h4", 1.0)),
                "rerouted": self.probe(flow(1, "h1", "h2", 0.0, True), flow(2, "h3", "h4", 0.5)),
            }
        )
        self.assertEqual([row["phase"] for row in rows], ["intact", "rerouted"])
        self.assertEqual(rows[0]["packet_loss_change"], 0.0)
        rerouted = rows[1]
        self.assertEqual(rerouted["flow_count"], 2)
        self.assertEqual(rerouted["failed_flow_count"], 1)
        self.assertEqual(rerouted["sent_mbps"], 2.0)
        self.assertEqual(rerouted["delivered_mbps"], 0.5)
        # The failed flow's offered 1 Mbps counts as sent and lost.
        self.assertEqual(rerouted["packet_loss_percent"], 75.0)
        self.assertEqual(rerouted["packet_loss_change"], 75.0)

    def sweep(self, fractions, delivered):
        return [
            {
                "name": "Load sweep",
                "measurements": [
                    {
                        "active_fraction": fraction,
                        "flow_count": 4,
                        "failed_flow_count": 0,
                        "offered_mbps": 40.0,
                        "measured_offered_mbps": 40.0,
                        "sent_mbps": 40.0,
                        "delivered_mbps": rate,
                        "minimum_flow_rate_fraction": rate / 80.0,
                        "oversubscription_ratio": 80.0 / rate,
                    }
                    for fraction, rate in zip(fractions, delivered)
                ],
            }
        ]

    def test_load_sweep_gets_one_row_per_active_fraction(self):
        rows = self.summarize(
            {
                "intact": self.sweep((0.5, 1.0), (20.0, 30.0)),
                "rerouted": self.sweep((0.5, 1.0), (10.0, 30.0)),
            }
        )
        by_key = {(row["phase"], row["active_fraction"]): row for row in rows}
        self.assertEqual(by_key["intact", 0.5]["packet_loss_percent"], 50.0)
        self.assertEqual(by_key["rerouted", 0.5]["packet_loss_percent"], 75.0)
        self.assertEqual(by_key["rerouted", 0.5]["packet_loss_change"], 25.0)
        self.assertEqual(by_key["rerouted", 1.0]["packet_loss_change"], 0.0)
        # The sweep's figures for its worst pair of ToRs are carried over.
        self.assertEqual(by_key["intact", 0.5]["minimum_flow_rate_fraction"], 0.25)
        self.assertEqual(by_key["intact", 0.5]["oversubscription_ratio"], 4.0)

    def test_no_packet_loss_when_no_flow_is_left(self):
        rows = self.summarize(
            {"intact": self.probe(flow(1, "h1", "h2", 1.0)), "rerouted": self.probe()}
        )
        self.assertEqual(rows[1]["flow_count"], 0)
        self.assertIsNone(rows[1]["packet_loss_percent"])
        self.assertIsNone(rows[1]["packet_loss_change"])

    def test_load_sweep_counts_failed_flows_as_not_delivered(self):
        # Two of four flows go to ToRs that the failure cut off: iperf3 reports
        # nothing for them, so the sweep's sent traffic covers only the others.
        after = self.sweep((1.0,), (20.0,))
        after[0]["measurements"][0].update(
            failed_flow_count=2, sent_mbps=20.4, measured_offered_mbps=20.0
        )
        rows = self.summarize(
            {"intact": self.sweep((1.0,), (40.0,)), "rerouted": after}
        )
        self.assertAlmostEqual(rows[1]["sent_mbps"], 40.4)
        self.assertAlmostEqual(rows[1]["packet_loss_percent"], 100 * (1 - 20 / 40.4))

    def test_experiment_without_traffic_gets_no_rows(self):
        static = [{"name": "Static topology analysis"}]
        self.assertEqual(self.summarize({"intact": static, "rerouted": static}), [])


class SeedSummaryTests(unittest.TestCase):
    def write_run(self, batch, name, topology, seed, rerouted_loss, failed, demand=1.0):
        """Write the results.json of a failure run with one load sweep."""
        rows = [
            {
                "experiment_index": 1,
                "experiment": "Load sweep",
                "active_fraction": 1.0,
                "phase": phase,
                "flow_count": 24,
                "failed_flow_count": failed if phase == "rerouted" else 0,
                "packet_loss_percent": loss,
                "packet_loss_change": loss - 10.0,
            }
            for phase, loss in (("intact", 10.0), ("rerouted", rerouted_loss))
        ]
        result = {
            "topology": {"name": topology, "parameters": {"tors": 12}},
            "routing": {"name": "ECMP shortest path", "parameters": {}},
            "traffic": {"name": "Matching host pairs", "seed": 1, "demand_mbps": demand},
            "phases": {"intact": [{"name": "Load sweep", "parameters": {"duration_seconds": 3}}]},
            "failure": {"mode": "link", "fraction": 0.1, "count": 3, "seed": seed, "summary": rows},
        }
        (batch / name).mkdir()
        (batch / name / "results.json").write_text(json.dumps(result))

    def test_runs_that_differ_only_in_seed_are_combined(self):
        with tempfile.TemporaryDirectory() as directory:
            batch = Path(directory)
            self.write_run(batch, "01-a", "Clos fat-tree", 1, 40.0, 12)
            self.write_run(batch, "02-b", "Clos fat-tree", 2, 60.0, 6)
            self.write_run(batch, "03-c", "RNG random graph", 1, 15.0, 0)
            (batch / "04-unfinished").mkdir()
            rows, skipped = summarize_failures.summarize(batch)
            with redirect_stdout(io.StringIO()):
                summarize_failures.main([str(batch)])
            written = list(csv.DictReader((batch / "failure-seeds.csv").open()))
        self.assertEqual(skipped, ["04-unfinished"])
        self.assertEqual(len(written), len(rows))
        rerouted = {row["topology"]: row for row in rows if row["phase"] == "rerouted"}
        fat_tree = rerouted["Clos fat-tree"]
        self.assertEqual(fat_tree["runs"], 2)
        self.assertEqual(fat_tree["failure_seeds"], "1 2")
        self.assertEqual(fat_tree["failure_size"], "fraction 0.1")
        self.assertEqual(fat_tree["packet_loss_percent_mean"], 50.0)
        self.assertEqual(fat_tree["packet_loss_percent_min"], 40.0)
        self.assertEqual(fat_tree["packet_loss_percent_max"], 60.0)
        self.assertEqual(fat_tree["packet_loss_change_mean"], 40.0)
        self.assertAlmostEqual(fat_tree["failed_flow_share_mean"], 0.375)
        self.assertIsNone(fat_tree["minimum_flow_rate_fraction_mean"])
        self.assertEqual(rerouted["RNG random graph"]["runs"], 1)

    def test_a_measurement_without_flows_has_no_packet_loss(self):
        with tempfile.TemporaryDirectory() as directory:
            batch = Path(directory)
            self.write_run(batch, "01-a", "Clos fat-tree", 1, 40.0, 0)
            self.write_run(batch, "02-hub-failed", "Clos fat-tree", 2, 0.0, 0)
            path = batch / "02-hub-failed" / "results.json"
            result = json.loads(path.read_text())
            result["failure"]["summary"][1].update(
                flow_count=0, packet_loss_percent=None, packet_loss_change=None
            )
            path.write_text(json.dumps(result))
            rows, _ = summarize_failures.summarize(batch)
        by_phase = {row["phase"]: row for row in rows}
        self.assertEqual(by_phase["intact"]["runs"], 2)
        self.assertEqual(by_phase["rerouted"]["runs"], 2)
        self.assertEqual(by_phase["rerouted"]["packet_loss_percent_mean"], 40.0)
        self.assertEqual(by_phase["rerouted"]["packet_loss_percent_min"], 40.0)
        self.assertIsNone(by_phase["rerouted"]["undelivered_percent_mean"])

    def test_flows_of_lost_hosts_count_as_undelivered(self):
        with tempfile.TemporaryDirectory() as directory:
            batch = Path(directory)
            self.write_run(batch, "01-a", "Clos fat-tree", 1, 25.0, 0)
            self.write_run(batch, "02-hub-failed", "Clos fat-tree", 2, 0.0, 0)
            # Before the failure, 24 flows send 120 Mbps. In run 1, 18 flows
            # are left, send 90 Mbps and deliver 67.5. In run 2, none is left.
            for name, flows, sent, delivered in (
                ("01-a", 18, 90.0, 67.5),
                ("02-hub-failed", 0, 0.0, 0.0),
            ):
                path = batch / name / "results.json"
                result = json.loads(path.read_text())
                intact, rerouted = result["failure"]["summary"]
                intact.update(sent_mbps=120.0, delivered_mbps=108.0)
                rerouted.update(
                    flow_count=flows, sent_mbps=sent, delivered_mbps=delivered
                )
                path.write_text(json.dumps(result))
            rows, _ = summarize_failures.summarize(batch)
        by_phase = {row["phase"]: row for row in rows}
        intact, rerouted = by_phase["intact"], by_phase["rerouted"]
        self.assertAlmostEqual(intact["undelivered_percent_mean"], 10.0)
        self.assertEqual(intact["lost_host_flow_percent_max"], 0.0)
        self.assertAlmostEqual(intact["undelivered_in_fabric_percent_mean"], 10.0)
        self.assertAlmostEqual(rerouted["undelivered_percent_min"], 43.75)
        self.assertAlmostEqual(rerouted["undelivered_percent_max"], 100.0)
        self.assertAlmostEqual(rerouted["lost_host_flow_percent_min"], 25.0)
        self.assertAlmostEqual(rerouted["lost_host_flow_percent_max"], 100.0)
        self.assertAlmostEqual(rerouted["undelivered_in_fabric_percent_min"], 0.0)
        self.assertAlmostEqual(rerouted["undelivered_in_fabric_percent_max"], 18.75)

    def test_runs_with_different_traffic_are_not_combined(self):
        with tempfile.TemporaryDirectory() as directory:
            batch = Path(directory)
            self.write_run(batch, "01-a", "Clos fat-tree", 1, 0.9, 0, demand=1.0)
            self.write_run(batch, "02-b", "Clos fat-tree", 2, 0.3, 0, demand=50.0)
            rows, _ = summarize_failures.summarize(batch)
        self.assertEqual([row["runs"] for row in rows], [1, 1, 1, 1])

    def test_unreadable_and_offline_runs_do_not_stop_the_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            batch = Path(directory)
            (batch / "01-cut-off").mkdir()
            (batch / "01-cut-off" / "results.json").write_text('{"failure": {"summ')
            offline = {
                "topology": {"name": "Clos fat-tree", "parameters": {}},
                "routing": {"name": "ECMP shortest path", "parameters": {}},
                "traffic": None,
                "phases": {"intact": [{"name": "Static topology analysis", "parameters": {}}]},
                "failure": {"mode": "link", "count": 1, "seed": 1, "summary": []},
            }
            (batch / "02-offline").mkdir()
            (batch / "02-offline" / "results.json").write_text(json.dumps(offline))
            rows, skipped = summarize_failures.summarize(batch)
        self.assertEqual(rows, [])
        self.assertEqual(skipped, ["01-cut-off"])

    def test_example_config_is_valid(self):
        runs = load_config(
            Path(__file__).resolve().parent.parent / "configs/experiment-config.failure-seeds.json"
        )
        self.assertEqual([run["failure"]["seed"] for run in runs], [1, 2, 3, 1, 2, 3])
        self.assertTrue(all(run["failure"]["fraction"] == 0.1 for run in runs))


class ConfigTests(unittest.TestCase):
    def test_valid_failure_is_normalized(self):
        config = run_config({"name": "Clos fat-tree"}, "ECMP shortest path", {"mode": "node"})
        self.assertEqual(config["failure"], {"mode": "node", "count": 1, "seed": 1})

    def test_no_failure_block(self):
        config = normalize_run_config({"topology": {"name": "Clos fat-tree"}}, "test")
        self.assertIsNone(config["failure"])

    def test_supported_pairs_are_accepted(self):
        for topology, routing in sorted(failures.SUPPORTED):
            config = run_config({"name": topology}, routing, {"mode": "link"})
            self.assertEqual(config["failure"]["mode"], "link")

    def test_unsupported_pair_raises_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            run_config({"name": "Leaf-spine Clos"}, "ECMP shortest path", {"mode": "link"})
        with self.assertRaises(NotImplementedError):
            run_config({"name": "Clos fat-tree"}, "Spraypoint", {"mode": "link"})

    def test_failures_can_be_chosen_in_every_supported_topology(self):
        for name in sorted({topology for topology, _ in failures.SUPPORTED}):
            topology = TOPOLOGIES[name]["builder"](**TOPOLOGIES[name]["parameters"])
            fabric = switches(topology)
            _, links = failures.choose(topology, "link", 2, seed=1)
            self.assertTrue(all(u in fabric and v in fabric for u, v in links))
            nodes, _ = failures.choose(topology, "node", 1, seed=1)
            self.assertTrue(set(nodes) <= fabric)
            remaining = failures.surviving(topology, nodes, [])
            self.assertFalse(set(failures.lost_hosts(topology, nodes)) & set(remaining))

    def test_invalid_values_are_rejected(self):
        for failure in (
            {"mode": "rack"},
            {"mode": "link", "count": 0},
            {"mode": "link", "seed": "x"},
            {"mode": "link", "fraction": 0},
            {"mode": "link", "fraction": 1.5},
            {"mode": "link", "fraction": True},
            {"mode": "link", "count": 1, "fraction": 0.1},
        ):
            with self.assertRaises(ValueError):
                run_config({"name": "Clos fat-tree"}, "ECMP shortest path", failure)

    def test_fraction_replaces_count(self):
        config = run_config(
            {"name": "Clos fat-tree"}, "ECMP shortest path", {"mode": "link", "fraction": 0.05}
        )
        self.assertEqual(config["failure"], {"mode": "link", "fraction": 0.05, "seed": 1})

    def test_sequential_probe_is_rejected(self):
        with self.assertRaises(ValueError):
            run_config(
                {"name": "Clos fat-tree"},
                "ECMP shortest path",
                {"mode": "link"},
                [{"name": "UDP per-flow probe", "concurrent": False}],
            )

    def test_experiments_with_their_own_failure_are_rejected(self):
        for name in ("Static failure test", "Failure sweep"):
            with self.assertRaisesRegex(ValueError, name):
                run_config(
                    {"name": "Clos fat-tree"},
                    "ECMP shortest path",
                    {"mode": "link"},
                    [{"name": name}],
                )


if __name__ == "__main__":
    unittest.main()
