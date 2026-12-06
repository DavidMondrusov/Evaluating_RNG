"""Offline tests for the max-concurrent-flow LP (paper §9.1 / Fig. 11).

Run from the repo root (needs scipy in the environment):
    python3 -m unittest tests/test_max_concurrent_flow.py -v
"""

import csv
import json
import random
import tempfile
import unittest
from pathlib import Path

from experiments.oversub_tests import max_concurrent_flow as mcf
from run_experiment import EXPERIMENTS
from topologies import rng


SPRAYPOINT = {"name": "Spraypoint", "parameters": {"p": 2, "h": 1}}


def ring_capacity():
    capacity = {}
    for u, v in (("A", "B"), ("B", "C"), ("C", "D"), ("D", "A")):
        capacity[(u, v)] = capacity[(v, u)] = 1.0
    return capacity


def small_rng():
    return rng.build_topology(
        n=12, d=3, hosts_per_switch=3, host_link_mbps=10,
        fabric_link_mbps=10 / 3, seed=1,
    )


class SolverTests(unittest.TestCase):
    def test_ring_matching_shares_links_so_ratio_is_two(self):
        # A->C and B->D each want 2 units; both need arcs B->C and A->D.
        capacity = ring_capacity()
        arcs = set(capacity)
        commodities = [
            ("A", "C", 2.0, mcf._prune(arcs, "A", "C")),
            ("B", "D", 2.0, mcf._prune(arcs, "B", "D")),
        ]
        lam, arc_flow, delivered, _ = mcf.solve(commodities, capacity)
        self.assertAlmostEqual(lam, 0.5, places=6)
        self.assertAlmostEqual(arc_flow / delivered, 2.0, places=6)

    def test_single_flow_alone_gets_its_max_flow(self):
        capacity = ring_capacity()
        commodities = [("A", "C", 2.0, mcf._prune(set(capacity), "A", "C"))]
        self.assertAlmostEqual(mcf.solve(commodities, capacity)[0], 1.0, places=6)

    def test_prune_drops_arcs_off_every_path(self):
        arcs = {("A", "B"), ("B", "C"), ("C", "D"), ("D", "A")}
        self.assertEqual(mcf._prune(arcs, "A", "C"), [("A", "B"), ("B", "C")])
        self.assertEqual(mcf._prune({("A", "B")}, "A", "C"), [])


class MatchingTests(unittest.TestCase):
    TORS = [f"s{index}" for index in range(1, 12)]

    def test_permutation_is_a_derangement(self):
        pairs = mcf._matching(self.TORS, "permutation", random.Random(3))
        self.assertEqual(sorted(s for s, _ in pairs), sorted(self.TORS))
        self.assertEqual(sorted(t for _, t in pairs), sorted(self.TORS))
        self.assertTrue(all(s != t for s, t in pairs))

    def test_pairs_are_bidirectional_and_skip_one_when_odd(self):
        pairs = mcf._matching(self.TORS, "pairs", random.Random(3))
        self.assertEqual(len(pairs), 10)
        self.assertTrue(all((t, s) in pairs for s, t in pairs))


class RngTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = mcf.analyze(small_rng(), SPRAYPOINT, matchings=5)

    def test_any_path_is_never_worse_than_spraypoint(self):
        by_key = {(row["matching"], row["mode"]): row for row in self.result["rows"]}
        for index in range(5):
            self.assertGreaterEqual(
                by_key[(index, "any_path")]["concurrent_flow_fraction"],
                by_key[(index, "spraypoint")]["concurrent_flow_fraction"] - 1e-9,
            )

    def test_mesh_ratio_is_at_least_mean_hops(self):
        # Lemma G.2: with equal-capacity links, mesh oversub >= mean path length.
        for row in self.result["rows"]:
            self.assertGreaterEqual(
                row["mesh_oversubscription_ratio"], row["mean_hops"] - 1e-6
            )

    def test_mesh_and_end_to_end_ratios_are_related_by_tor_ratio(self):
        self.assertAlmostEqual(self.result["tor_oversubscription_ratio"], 3.0)
        for row in self.result["rows"]:
            self.assertAlmostEqual(
                row["end_to_end_ratio_raw"],
                row["mesh_oversubscription_ratio"] * 3.0,
            )

    def test_reports_model_and_worst_case(self):
        self.assertIn("mesh_oversubscription_ratio", self.result["model"])
        summary = self.result["summary"]["spraypoint"]
        self.assertEqual(summary["valid_matchings"], 5)
        self.assertEqual(
            summary["worst_mesh_oversubscription_ratio"],
            summary["mesh_oversubscription_ratio"]["max"],
        )

    def test_any_path_only_runs_without_spraypoint(self):
        result = mcf.analyze(
            small_rng(), {"name": "ECMP shortest path"}, matchings=1,
            modes=("any_path",),
        )
        self.assertEqual(list(result["summary"]), ["any_path"])
        self.assertNotIn("model", result)

    def test_spraypoint_mode_requires_spraypoint_routing(self):
        with self.assertRaises(ValueError):
            mcf.analyze(small_rng(), {"name": "ECMP shortest path"}, matchings=1)

    def test_rejects_bad_parameters(self):
        for bad in ({"matchings": 0}, {"traffic": "clique"}, {"modes": ["x"]}):
            with self.assertRaises(ValueError):
                mcf.analyze(small_rng(), SPRAYPOINT, **bad)


class RunnerTests(unittest.TestCase):
    def test_registered_as_static_spraypoint_experiment(self):
        definition = EXPERIMENTS["Max-concurrent-flow LP"]
        self.assertFalse(definition["requires_network"])
        self.assertTrue(definition["needs_routing"])

    def test_run_writes_csv_and_json_without_inf(self):
        with tempfile.TemporaryDirectory() as output_dir:
            result = mcf.run(small_rng(), output_dir, SPRAYPOINT, matchings=2)
            csv_text = (Path(output_dir) / result["csv_file"]).read_text()
            rows = list(csv.DictReader(csv_text.splitlines()))
            written = json.loads((Path(output_dir) / result["json_file"]).read_text())
        self.assertEqual(len(rows), 4)
        self.assertNotIn("inf", csv_text)
        self.assertEqual(len(written["rows"]), 4)
        self.assertNotIn("rows", result)


if __name__ == "__main__":
    unittest.main()
