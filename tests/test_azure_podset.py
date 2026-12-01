"""Offline tests for the three-tier podset Azure Clos.

Run from the repo root:  python3 -m unittest tests/test_azure_podset.py -v
"""

import collections
import unittest

from experiments import static_experiment
from run_experiment import TOPOLOGIES, normalize_run_config
from topologies import azure_clos, leaf_spine


class AzurePodsetTests(unittest.TestCase):
    def test_default_shape(self):
        topology = azure_clos.build_topology()
        node_layers = collections.Counter(
            attributes["layer"] for _, attributes in topology.nodes(data=True)
        )
        link_types = collections.Counter(
            attributes["type"] for _, _, attributes in topology.edges(data=True)
        )

        self.assertEqual(node_layers["edge"], 16)
        self.assertEqual(node_layers["aggregation"], 8)
        self.assertEqual(node_layers["core"], 8)
        self.assertEqual(node_layers["leaf"], 32)
        self.assertEqual(topology.number_of_nodes(), 64)
        self.assertEqual(topology.number_of_edges(), 100)
        self.assertEqual(
            link_types,
            collections.Counter(
                {
                    "edge_leaf": 32,
                    "aggregation_edge": 32,
                    "core_aggregation": 32,
                    "podset_link": 4,
                }
            ),
        )
        self.assertEqual(topology.graph["hosts_per_leaf"], 2)
        self.assertEqual(topology.graph["host_mode"], "server")
        self.assertEqual(topology.graph["podset_oversubscription"], 4.0)
        self.assertEqual(topology.graph["capacity_unit"], "Mbps")

    def test_ports_per_tier_follow_the_counts(self):
        topology = azure_clos.build_topology()
        degrees = collections.Counter()
        for node, attributes in topology.nodes(data=True):
            if attributes["type"] == "switch":
                degrees[(attributes["layer"], topology.degree(node))] += 1

        self.assertEqual(
            degrees,
            collections.Counter(
                {("edge", 4): 16, ("aggregation", 8): 8, ("core", 5): 8}
            ),
        )

    def test_tier_ratios_and_cut_oversubscription(self):
        topology = azure_clos.build_topology(
            podsets=2, pods_per_podset=3, tors_per_pod=24, servers_per_tor=8,
            tier1_per_pod=8, spines_per_podset=24, inter_podset_links=5,
            host_link_mbps=40000,
        )
        ratios = collections.defaultdict(set)
        for switch in static_experiment._switch_table(topology):
            ratios[switch["layer"]].add(switch["oversubscription_ratio"])

        self.assertEqual(ratios["edge"], {None})
        self.assertEqual(ratios["aggregation"], {1.0})
        self.assertAlmostEqual(topology.graph["podset_oversubscription"], 4.8)
        self.assertEqual(topology.graph["hosts_per_leaf"], 8)

    def test_fabric_ratio_does_not_depend_on_servers_per_tor(self):
        fewer_hosts = azure_clos.build_topology(
            servers_per_tor=2, tier1_per_pod=2, inter_podset_links=1
        )
        more_hosts = azure_clos.build_topology(
            servers_per_tor=8, tier1_per_pod=2, inter_podset_links=1
        )

        fewer_result = static_experiment.analyze(fewer_hosts)
        more_result = static_experiment.analyze(more_hosts)

        self.assertEqual(
            fewer_result["maximum_oversubscription_ratio"],
            more_result["maximum_oversubscription_ratio"],
        )
        self.assertEqual(
            fewer_result["maximum_oversubscription_ratio"], 1.0
        )
        self.assertNotEqual(
            fewer_result["podset_oversubscription"],
            more_result["podset_oversubscription"],
        )

    def test_published_scale_counts(self):
        topology = azure_clos.build_topology(
            podsets=2, pods_per_podset=3, tors_per_pod=24, servers_per_tor=8,
            tier1_per_pod=8, spines_per_podset=24, inter_podset_links=5,
        )
        layers = collections.Counter(
            attributes["layer"] for _, attributes in topology.nodes(data=True)
        )

        self.assertEqual(layers["edge"], 144)
        self.assertEqual(layers["aggregation"], 48)
        self.assertEqual(layers["core"], 48)
        self.assertEqual(layers["leaf"], 1152)
        self.assertEqual(topology.number_of_edges(), 3576)

    def test_podset_links_join_spine_layers_only(self):
        topology = azure_clos.build_topology()
        cross = [
            (source, target)
            for source, target, attributes in topology.edges(data=True)
            if attributes["type"] == "podset_link"
        ]

        self.assertEqual(len(cross), 4)
        for source, target in cross:
            self.assertEqual(topology.nodes[source]["layer"], "core")
            self.assertEqual(topology.nodes[target]["layer"], "core")
            self.assertNotEqual(source, target)

    def test_stub_mode_puts_one_full_rate_host_per_tor(self):
        topology = azure_clos.build_topology(host_mode="stub")
        hosts = [
            node for node, attributes in topology.nodes(data=True)
            if attributes["type"] == "host"
        ]

        self.assertEqual(len(hosts), 16)
        self.assertEqual(
            {attributes["capacity"]
             for _, _, attributes in topology.edges(data=True)
             if attributes["type"] == "edge_leaf"},
            {20},
        )

    def test_static_analysis_sees_two_paths_per_tor_pair(self):
        topology = azure_clos.build_topology()
        analysis = static_experiment.analyze(topology)
        pairs = analysis["pair_analysis"]

        self.assertEqual(analysis["topology_summary"]["tor_count"], 16)
        self.assertEqual(pairs["edge_disjoint_paths"], {
            "min": 2, "median": 2.0, "mean": 2.0, "max": 2,
        })
        self.assertEqual(pairs["pair_capacity_mbps"]["min"], 20.0)
        self.assertEqual(pairs["shortest_path_hops"]["min"], 2)
        self.assertEqual(pairs["shortest_path_hops"]["max"], 5)
        self.assertEqual(analysis["podset_oversubscription"], 4.0)

    def test_invalid_parameters_rejected(self):
        cases = (
            {"podsets": 1},
            {"podsets": 0},
            {"inter_podset_links": 5, "spines_per_podset": 4},
            {"tors_per_pod": 0},
            {"servers_per_tor": 0},
            {"tier1_per_pod": 0},
            {"spines_per_podset": 0},
            {"podsets": True},
            {"host_link_mbps": 0},
            {"buffer_packets": 0},
            {"host_mode": "single"},
        )
        for parameters in cases:
            with self.subTest(parameters=parameters):
                with self.assertRaises(ValueError):
                    azure_clos.build_topology(**parameters)

    def test_runner_accepts_both_clos_configs(self):
        config = normalize_run_config(
            {
                "topology": {
                    "name": "Azure Clos",
                    "parameters": {"tors_per_pod": 6},
                },
                "routing": {"name": "ECMP shortest path"},
            },
            "test config",
        )
        self.assertEqual(config["topology"]["parameters"]["tors_per_pod"], 6)
        self.assertIn("Azure Clos", TOPOLOGIES)
        self.assertIn("Leaf-spine Clos", TOPOLOGIES)
        self.assertIn(
            "leaves", TOPOLOGIES["Leaf-spine Clos"]["parameters"]
        )
        with self.assertRaisesRegex(ValueError, "topology.parameters: podsets"):
            normalize_run_config(
                {
                    "topology": {
                        "name": "Azure Clos",
                        "parameters": {"podsets": 1},
                    }
                },
                "test config",
            )
        with self.assertRaisesRegex(ValueError, "unknown field"):
            normalize_run_config(
                {
                    "topology": {
                        "name": "Azure Clos",
                        "parameters": {"leaves": 4},
                    }
                },
                "test config",
            )

    def test_spraypoint_compiles_on_the_podset_fabric(self):
        from routing import spraypoint as spraypoint_routing

        topology = azure_clos.build_topology()
        fabric = spraypoint_routing.fabric_from_topology(topology)
        _, params_class = spraypoint_routing.load_protocol()
        from spraypoint import RuleCompiler

        rules = RuleCompiler(
            fabric, params_class(p=2, h=1, l=None)
        ).compile_full_mesh()
        self.assertEqual(set(rules), set(fabric.switches))
        simulator = spraypoint_routing.load_simulator()(fabric, rules)
        hosts = [host.name for host in fabric.all_hosts()]
        for source in hosts:
            for destination in hosts:
                if source != destination:
                    self.assertEqual(
                        simulator.deliveries(source, destination),
                        {("delivered", destination)},
                    )

    def test_leaf_spine_builder_is_unchanged(self):
        topology = leaf_spine.build_topology(
            leaves=4, spines=2, hosts_per_leaf=2, host_mode="stub"
        )
        self.assertEqual(topology.graph["hosts_per_leaf"], 2)
        self.assertEqual(topology.graph["host_mode"], "stub")


if __name__ == "__main__":
    unittest.main()
