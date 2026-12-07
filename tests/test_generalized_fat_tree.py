"""Offline tests for the paper-shaped Clos fat tree.

Run from the repo root:  python3 -m unittest tests/test_generalized_fat_tree.py -v
"""

import collections
import unittest

import networkx

from experiments import static_experiment
from run_experiment import TOPOLOGIES, normalize_run_config
from topologies import generalized_fat_tree


def layers(topology):
    counts = collections.Counter()
    for _, attributes in topology.nodes(data=True):
        counts[(attributes["type"], attributes["layer"])] += 1
    return counts


class GeneralizedFatTreeTests(unittest.TestCase):
    def test_default_is_the_figure_one_fat_tree(self):
        """radix 4 with 12 ToRs is the paper's Figure 1a fat tree."""
        topology = generalized_fat_tree.build_topology()
        switches = [
            node for node, attributes in topology.nodes(data=True)
            if attributes["type"] == "switch"
        ]

        self.assertEqual({topology.degree(node) for node in switches}, {4})
        self.assertEqual(
            layers(topology),
            collections.Counter(
                {
                    ("switch", "edge"): 12,
                    ("switch", "aggregation"): 8,
                    ("switch", "core"): 2,
                    ("host", "leaf"): 24,
                }
            ),
        )
        self.assertEqual(
            collections.Counter(
                attributes["type"] for _, _, attributes in topology.edges(data=True)
            ),
            collections.Counter(
                {
                    "edge_leaf": 24,
                    "aggregation_edge": 24,
                    "core_aggregation": 8,
                }
            ),
        )
        self.assertEqual(topology.graph["hosts_per_leaf"], 2)
        self.assertEqual(topology.graph["host_mode"], "server")
        self.assertEqual(topology.graph["capacity_unit"], "Mbps")

    def test_matched_fat_tree_sizes_keep_short_paths_and_regular_radix(self):
        sizes = (
            (8, 12), (8, 24), (12, 36), (8, 48), (20, 60),
            (24, 72), (16, 96), (40, 120), (24, 144), (60, 180),
            (24, 216), (88, 264), (104, 312), (120, 360),
            (32, 384), (24, 432), (80, 480), (88, 528),
            (40, 600), (72, 648),
        )
        for radix, tors in sizes:
            with self.subTest(radix=radix, tors=tors):
                pods = tors // (3 * radix // 4)
                self.assertEqual(radix % pods, 0)
                topology = generalized_fat_tree.build_topology(
                    radix=radix, tors=tors
                )
                switches = [
                    node
                    for node, attributes in topology.nodes(data=True)
                    if attributes["type"] == "switch"
                ]
                switch_graph = topology.subgraph(switches)
                spines = [
                    node
                    for node in switches
                    if topology.nodes[node]["layer"] == "core"
                ]

                self.assertTrue(networkx.is_connected(switch_graph))
                self.assertEqual(
                    {topology.degree(node) for node in switches}, {radix}
                )
                self.assertEqual(
                    {topology.degree(node) for node in spines}, {radix}
                )
                tors_nodes = [
                    node
                    for node in switches
                    if topology.nodes[node]["layer"] == "edge"
                ]
                self.assertEqual(
                    max(
                        networkx.shortest_path_length(
                            switch_graph, source, target
                        )
                        for index, source in enumerate(tors_nodes)
                        for target in tors_nodes[index + 1:]
                    ),
                    4,
                )

    def test_rejects_more_pods_than_spine_radix_can_reach(self):
        with self.assertRaisesRegex(ValueError, "number of pods must not"):
            generalized_fat_tree.build_topology(radix=8, tors=60)

    def test_paper_instance_has_1760_switches(self):
        """radix 128 with 960 ToRs is the fabric the paper compares against."""
        topology = generalized_fat_tree.build_topology(radix=128, tors=960)
        switches = [
            node for node, attributes in topology.nodes(data=True)
            if attributes["type"] == "switch"
        ]

        self.assertEqual(len(switches), 1760)
        self.assertEqual(
            layers(topology)[("switch", "aggregation")], 640
        )
        self.assertEqual(layers(topology)[("switch", "core")], 160)
        self.assertEqual(layers(topology)[("host", "leaf")], 61440)
        self.assertEqual(topology.number_of_edges(), 143360)
        self.assertEqual({topology.degree(node) for node in switches}, {128})
        self.assertTrue(networkx.is_connected(topology.subgraph(switches)))

    def test_link_capacities_are_uniform_and_ratios_are_from_ports(self):
        topology = generalized_fat_tree.build_topology(
            radix=8, tors=24, host_link_mbps=10
        )
        capacities = {
            attributes["type"]: attributes["capacity"]
            for _, _, attributes in topology.edges(data=True)
        }
        self.assertEqual(
            capacities,
            {
                "edge_leaf": 10,
                "aggregation_edge": 10,
                "core_aggregation": 10,
            },
        )
        ratios = collections.defaultdict(set)
        for switch in static_experiment._switch_table(topology):
            ratios[switch["layer"]].add(switch["oversubscription_ratio"])
        self.assertEqual(ratios["edge"], {None})
        self.assertEqual(ratios["aggregation"], {3.0})

    def test_static_analysis_reports_one_path_per_tor_uplink(self):
        topology = generalized_fat_tree.build_topology(radix=8, tors=24)
        analysis = static_experiment.analyze(topology)
        pairs = analysis["pair_analysis"]

        self.assertEqual(analysis["maximum_oversubscription_ratio"], 3.0)
        self.assertEqual(analysis["topology_summary"]["tor_count"], 24)
        self.assertEqual(pairs["edge_disjoint_paths"]["min"], 4)
        self.assertEqual(pairs["pair_capacity_mbps"]["min"], 40.0)
        self.assertEqual(pairs["single_path_capacity_min_mbps"]["min"], 10.0)
        self.assertTrue(analysis["topology_summary"]["is_connected"])

    def test_fixed_hosts_mode_preserves_ratios_and_scales_to_480_tors(self):
        parameters = {
            "hosts_per_tor": 2,
            "tors_per_pod": 6,
        }
        topology = generalized_fat_tree.build_topology(
            tors=24, **parameters
        )
        switches = [
            node for node, attributes in topology.nodes(data=True)
            if attributes["type"] == "switch"
        ]
        self.assertTrue(
            networkx.is_connected(topology.subgraph(switches))
        )
        self.assertEqual(layers(topology)[("host", "leaf")], 48)
        self.assertEqual(topology.graph["hosts_per_leaf"], 2)
        self.assertEqual(
            {topology.degree(node) for node in switches
             if topology.nodes[node]["layer"] == "edge"},
            {4},
        )
        self.assertEqual(
            {topology.degree(node) for node in switches
             if topology.nodes[node]["layer"] == "aggregation"},
            {8},
        )
        analysis = static_experiment.analyze(topology, pair_sample=4)
        self.assertEqual(analysis["maximum_oversubscription_ratio"], 3.0)
        self.assertEqual(
            analysis["pair_analysis"]["edge_disjoint_paths"]["min"], 2
        )

        large = generalized_fat_tree.build_topology(
            tors=480, **parameters
        )
        self.assertEqual(layers(large)[("host", "leaf")], 960)
        self.assertEqual(large.graph["pods"], 80)

    def test_fixed_hosts_mode_rejects_unmatched_sizes_and_radices(self):
        cases = (
            {"tors": 25},
            {"tors": 6},
            {"tors_per_pod": 5},
            {"aggregation_radix": 7},
            {"tors": 480, "spine_radix": 159},
        )
        for parameters in cases:
            with self.subTest(parameters=parameters):
                with self.assertRaises(ValueError):
                    generalized_fat_tree.build_topology(
                        **{
                            "hosts_per_tor": 2,
                            "tors_per_pod": 6,
                            **parameters,
                        }
                    )

    def test_invalid_parameters_rejected(self):
        cases = (
            {"radix": 10},
            {"radix": 2},
            {"radix": True},
            {"tors": 13, "radix": 8},
            {"tors": 18, "radix": 8},
            {"tors": 60, "radix": 8},
            {"tors": 12, "radix": 16},
            {"tors": True},
            {"host_link_mbps": 0},
            {"host_link_mbps": float("inf")},
            {"delay_ms": 0},
            {"buffer_packets": 0},
        )
        for parameters in cases:
            with self.subTest(parameters=parameters):
                with self.assertRaises(ValueError):
                    generalized_fat_tree.build_topology(**parameters)

    def test_runner_accepts_config_and_validates_parameters(self):
        config = normalize_run_config(
            {
                "topology": {
                    "name": "Clos fat-tree",
                    "parameters": {"radix": 8, "tors": 24},
                },
                "routing": {"name": "Spraypoint"},
            },
            "test config",
        )
        self.assertIn("Clos fat-tree", TOPOLOGIES)
        self.assertEqual(
            config["topology"]["parameters"],
            {
                **generalized_fat_tree.DEFAULT_PARAMETERS,
                "radix": 8,
                "tors": 24,
            },
        )
        fixed_config = normalize_run_config(
            {
                "topology": {
                    "name": "Clos fat-tree",
                    "parameters": {
                        "tors": 24,
                        "hosts_per_tor": 2,
                        "tors_per_pod": 6,
                    },
                },
                "routing": {"name": "Spraypoint"},
            },
            "fixed-host config",
        )
        self.assertEqual(
            fixed_config["topology"]["parameters"]["hosts_per_tor"], 2
        )
        with self.assertRaisesRegex(ValueError, "topology.parameters: tors"):
            normalize_run_config(
                {
                    "topology": {
                        "name": "Clos fat-tree",
                        "parameters": {"tors": 13},
                    }
                },
                "test config",
            )
        with self.assertRaisesRegex(ValueError, "unknown field"):
            normalize_run_config(
                {
                    "topology": {
                        "name": "Clos fat-tree",
                        "parameters": {"k": 4},
                    }
                },
                "test config",
            )


if __name__ == "__main__":
    unittest.main()
