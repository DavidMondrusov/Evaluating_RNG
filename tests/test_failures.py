import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import fnss

import failures
import summarize_failures
from experiments import iperf
from experiments.iperf import source_ports
from run_experiment import load_config, normalize_run_config
from topologies import generalized_fat_tree


def switches(topology):
    return {n for n, a in topology.nodes(data=True) if a["type"] == "switch"}


def flow(flow_id, source, destination, rate, failed=False, connect_failed=False):
    return {
        "flow_id": flow_id,
        "source_host": source,
        "destination_host": destination,
        "offered_mbps": 1.0,
        "server_received_rate": rate,
        "flow_failed": failed,
        "connect_failed": connect_failed,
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
        self.assertEqual(len(links), round(0.25 * len(fabric_links)))
        nodes, _ = failures.choose(self.topology, "node", fraction=0.5, seed=1)
        self.assertEqual(len(nodes), round(0.5 * len(fabric)))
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


class CompareTests(unittest.TestCase):
    def test_flow_classes(self):
        intact = flow(1, "h1", "h2", 1.0)
        self.assertEqual(failures.flow_class(intact, flow(1, "h1", "h2", 1.0), set()), "unaffected")
        self.assertEqual(failures.flow_class(intact, flow(1, "h1", "h2", 0.5), set()), "degraded")
        self.assertEqual(failures.flow_class(intact, flow(1, "h1", "h2", 0.0, True), set()), "fabric_dead")
        self.assertEqual(
            failures.flow_class(intact, flow(1, "h1", "h2", 0.0, True, connect_failed=True), set()),
            "connect_failed",
        )
        self.assertEqual(failures.flow_class(intact, flow(1, "h1", "h2", 0.0, True), {"h2"}), "endpoint_lost")
        dead = flow(1, "h1", "h2", 0.0, True)
        self.assertEqual(failures.flow_class(dead, dead, set()), "failed_intact")

    def test_source_ports_depend_only_on_seed(self):
        ports = source_ports(range(1, 101), seed=7)
        self.assertEqual(ports, source_ports(range(1, 101), seed=7))
        self.assertNotEqual(ports, source_ports(range(1, 101), seed=8))
        self.assertEqual(len(set(ports.values())), 100)
        self.assertTrue(all(port < 32768 for port in ports.values()))

    def test_compare_flows_writes_rows_and_counts(self):
        phases = {
            "intact": [flow(1, "h1", "h2", 1.0), flow(2, "h3", "h4", 1.0)],
            "stale": [flow(1, "h1", "h2", 0.0, True), flow(2, "h3", "h4", 1.0)],
            "rerouted": [flow(1, "h1", "h2", 1.0), flow(2, "h3", "h4", 1.0)],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "flows.csv"
            counts = failures.compare_flows(phases, set(), path)
            rows = list(csv.DictReader(path.open()))
        self.assertEqual(counts, {"stale": {"fabric_dead": 1, "unaffected": 1}, "rerouted": {"unaffected": 2}})
        self.assertEqual([row["stale_class"] for row in rows], ["fabric_dead", "unaffected"])


class SummarizeTests(unittest.TestCase):
    def summarize(self, phases, lost=frozenset()):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "summary.csv"
            rows = failures.summarize(phases, lost, path)
            written = list(csv.DictReader(path.open()))
        self.assertEqual(len(written), len(rows))
        return rows

    def probe(self, *flows):
        return [{"name": "UDP per-flow probe", "flows": list(flows)}]

    def test_probe_totals_and_fraction_of_intact(self):
        rows = self.summarize(
            {
                "intact": self.probe(flow(1, "h1", "h2", 1.0), flow(2, "h3", "h4", 1.0)),
                "stale": self.probe(flow(1, "h1", "h2", 0.0, True), flow(2, "h3", "h4", 0.5)),
                "rerouted": self.probe(flow(1, "h1", "h2", 1.0), flow(2, "h3", "h4", 1.0)),
            }
        )
        self.assertEqual([row["phase"] for row in rows], ["intact", "stale", "rerouted"])
        stale = rows[1]
        self.assertEqual(stale["flow_count"], 2)
        self.assertEqual(stale["failed_flow_count"], 1)
        self.assertEqual(stale["offered_mbps"], 2.0)
        self.assertEqual(stale["delivered_mbps"], 0.5)
        self.assertEqual(stale["delivered_fraction_of_intact"], 0.25)
        self.assertEqual(rows[2]["delivered_fraction_of_intact"], 1.0)

    def test_attached_totals_leave_out_flows_of_lost_hosts(self):
        rows = self.summarize(
            {
                "intact": self.probe(flow(1, "h1", "h2", 1.0), flow(2, "h3", "h4", 1.0)),
                "stale": self.probe(flow(1, "h1", "h2", 0.0, True), flow(2, "h3", "h4", 1.0)),
                "rerouted": self.probe(flow(1, "h1", "h2", 0.0, True), flow(2, "h3", "h4", 1.0)),
            },
            lost={"h2"},
        )
        rerouted = rows[2]
        self.assertEqual(rerouted["delivered_fraction_of_intact"], 0.5)
        self.assertEqual(rerouted["attached_flow_count"], 1)
        self.assertEqual(rerouted["attached_failed_flow_count"], 0)
        self.assertEqual(rerouted["attached_delivered_fraction_of_intact"], 1.0)

    def test_load_sweep_gets_one_row_per_active_fraction(self):
        def sweep(*delivered):
            return [
                {
                    "name": "Load sweep",
                    "measurements": [
                        {
                            "active_fraction": fraction,
                            "flow_count": 4,
                            "failed_flow_count": 0 if rate else 4,
                            "offered_mbps": 40.0,
                            "delivered_mbps": rate,
                            "valid": bool(rate),
                        }
                        for fraction, rate in zip((0.5, 1.0), delivered)
                    ],
                }
            ]

        rows = self.summarize(
            {"intact": sweep(20.0, 40.0), "stale": sweep(5.0, 0.0), "rerouted": sweep(20.0, 30.0)}
        )
        fractions = {
            (row["phase"], row["active_fraction"]): row["delivered_fraction_of_intact"]
            for row in rows
        }
        self.assertEqual(fractions["stale", 0.5], 0.25)
        self.assertEqual(fractions["stale", 1.0], 0.0)
        self.assertEqual(fractions["rerouted", 1.0], 0.75)
        self.assertNotIn("attached_flow_count", rows[0])

    def test_no_fraction_when_nothing_was_delivered_while_intact(self):
        dead = self.probe(flow(1, "h1", "h2", 0.0, True))
        rows = self.summarize({"intact": dead, "stale": dead, "rerouted": dead})
        self.assertIsNone(rows[1]["delivered_fraction_of_intact"])

    def test_experiment_without_traffic_gets_no_rows(self):
        static = [{"name": "Static topology analysis"}]
        self.assertEqual(
            self.summarize({"intact": static, "stale": static, "rerouted": static}), []
        )


class SeedSummaryTests(unittest.TestCase):
    def write_run(self, batch, name, topology, seed, stale_fraction, failed):
        """Write the results.json of a failure run with one load sweep."""
        rows = [
            {
                "experiment_index": 1,
                "experiment": "Load sweep",
                "active_fraction": 1.0,
                "phase": phase,
                "flow_count": 24,
                "failed_flow_count": failed if phase == "stale" else 0,
                "delivered_fraction_of_intact": fraction,
            }
            for phase, fraction in (("intact", 1.0), ("stale", stale_fraction))
        ]
        result = {
            "topology": {"name": topology, "parameters": {"tors": 12}},
            "routing": {"name": "ECMP shortest path", "parameters": {}},
            "traffic": {"name": "Matching host pairs", "seed": 1},
            "failure": {"mode": "link", "fraction": 0.1, "count": 3, "seed": seed, "summary": rows},
        }
        (batch / name).mkdir()
        (batch / name / "results.json").write_text(json.dumps(result))

    def test_runs_that_differ_only_in_seed_are_combined(self):
        with tempfile.TemporaryDirectory() as directory:
            batch = Path(directory)
            self.write_run(batch, "01-a", "Clos fat-tree", 1, 0.4, 12)
            self.write_run(batch, "02-b", "Clos fat-tree", 2, 0.6, 6)
            self.write_run(batch, "03-c", "RNG random graph", 1, 0.9, 0)
            (batch / "04-unfinished").mkdir()
            rows, skipped = summarize_failures.summarize(batch)
            with redirect_stdout(io.StringIO()):
                summarize_failures.main([str(batch)])
            written = list(csv.DictReader((batch / "failure-seeds.csv").open()))
        self.assertEqual(skipped, ["04-unfinished"])
        self.assertEqual(len(written), len(rows))
        stale = {row["topology"]: row for row in rows if row["phase"] == "stale"}
        fat_tree = stale["Clos fat-tree"]
        self.assertEqual(fat_tree["runs"], 2)
        self.assertEqual(fat_tree["failure_seeds"], "1 2")
        self.assertEqual(fat_tree["failure_size"], "fraction 0.1")
        self.assertAlmostEqual(fat_tree["delivered_fraction_of_intact_mean"], 0.5)
        self.assertEqual(fat_tree["delivered_fraction_of_intact_min"], 0.4)
        self.assertEqual(fat_tree["delivered_fraction_of_intact_max"], 0.6)
        self.assertAlmostEqual(fat_tree["failed_flow_share_mean"], 0.375)
        self.assertIsNone(fat_tree["attached_delivered_fraction_of_intact_mean"])
        self.assertEqual(stale["RNG random graph"]["runs"], 1)

    def test_example_config_is_valid(self):
        runs = load_config(
            Path(__file__).resolve().parent.parent / "experiment-config.failure-seeds.json"
        )
        self.assertEqual([run["failure"]["seed"] for run in runs], [1, 2, 3, 1, 2, 3])
        self.assertTrue(all(run["failure"]["fraction"] == 0.1 for run in runs))


class ConnectFailedTests(unittest.TestCase):
    # The JSON result that an iperf3 client prints when it did not get as far
    # as sending traffic (shortened). iperf3 says what went wrong only on the
    # line after it.
    NO_TRAFFIC = '{"start": {"connected": [], "version": "iperf 3.9"}, "intervals": [], "end": {}}\n'

    def probe_result(self, client_output):
        """Run one flow whose iperf3 client prints `client_output` and fails."""

        class Process:
            def __init__(self, output, returncode=0, running=False):
                self.output = output
                self.returncode = returncode
                self.running = running

            def communicate(self, timeout=None):
                return self.output, None

            def poll(self):
                return None if self.running else self.returncode

            def send_signal(self, _signal):
                self.running = False

        class Host:
            def IP(self):
                return "10.0.0.2"

            def popen(self, command, **_kwargs):
                if command[:2] == ["iperf3", "-s"]:
                    return Process("server output", running=True)
                if command[0] == "iperf3":
                    return Process(client_output, returncode=1)
                return Process("1 packets transmitted, 0 received, 100% packet loss\n")

        class Network:
            def get(self, _name):
                return Host()

        flows = {1: ("source", "destination", 1.0)}
        host_names = {"source": "h1", "destination": "h2"}
        with tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8") as log_file:
            measured = iperf.run_flows_concurrently(
                Network(), flows, host_names, 5, log_file, {1: {"avg_rtt_ms": 1.0}}
            )
        return iperf._result(1, "source", "destination", host_names, 1.0, measured[1])

    def test_failed_control_connection_is_connect_failed(self):
        result = self.probe_result(
            self.NO_TRAFFIC
            + "iperf3: error - unable to send control message: Bad file descriptor\n"
        )
        self.assertTrue(result["flow_failed"])
        self.assertTrue(result["connect_failed"])

    def test_unopened_udp_stream_is_not_connect_failed(self):
        result = self.probe_result(
            self.NO_TRAFFIC
            + "iperf3: error - unable to read from stream socket: "
            "Resource temporarily unavailable\n"
        )
        self.assertTrue(result["flow_failed"])
        self.assertFalse(result["connect_failed"])


class ConfigTests(unittest.TestCase):
    def test_valid_failure_is_normalized(self):
        config = run_config({"name": "Clos fat-tree"}, "ECMP shortest path", {"mode": "node"})
        self.assertEqual(config["failure"], {"mode": "node", "count": 1, "seed": 1})

    def test_no_failure_block(self):
        config = normalize_run_config({"topology": {"name": "Clos fat-tree"}}, "test")
        self.assertIsNone(config["failure"])

    def test_unsupported_pair_raises_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            run_config({"name": "Azure Clos"}, "ECMP shortest path", {"mode": "link"})
        with self.assertRaises(NotImplementedError):
            run_config({"name": "Clos fat-tree"}, "Spraypoint", {"mode": "link"})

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


if __name__ == "__main__":
    unittest.main()
