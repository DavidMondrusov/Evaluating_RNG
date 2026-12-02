"""Offline tests for the RNG paper's oversubscription model (Model 7.3).

Run from the repo root:
    python3 -m unittest tests/test_oversubscription_model.py -v
"""

import json
import math
import tempfile
import unittest
from pathlib import Path

from experiments.oversub_tests import oversubscription_model as model
from run_experiment import EXPERIMENTS
from topologies import generalized_fat_tree, rng


PAPER_DEFAULT = {"n": 1000, "d": 64, "p": 4, "h": 2}
SPRAYPOINT = {"name": "Spraypoint", "parameters": {"p": 2, "h": 1, "l": None}}


def ratio(**parameters):
    return model.mesh_model(**parameters)["mesh_oversubscription_ratio"]


class MeshModelTests(unittest.TestCase):
    def test_paper_default_matches_reported_value(self):
        # §9.1: the default "offers an oversubscription ratio of 3.25".
        self.assertAlmostEqual(ratio(**PAPER_DEFAULT), 3.25, delta=0.05)

    def test_paper_default_is_in_regime(self):
        self.assertTrue(model.regime(**PAPER_DEFAULT)["in_regime"])

    def test_footnote_approximation_for_h_2(self):
        # Footnote 7: for h=2, log_d(n/p) + 2 approximates Model 7.3 well.
        for n, d, p in ((1000, 64, 4), (2000, 64, 4), (1000, 96, 4)):
            approximation = math.log(n / p, d) + 2
            self.assertAlmostEqual(
                ratio(n=n, d=d, p=p, h=2), approximation,
                delta=0.1 * approximation,
            )

    def test_trends_match_figure_11(self):
        base = dict(PAPER_DEFAULT)
        bigger_n = ratio(**(base | {"n": 4000}))
        more_d = ratio(**(base | {"d": 96}))
        self.assertGreater(bigger_n, ratio(**base))
        self.assertLess(more_d, ratio(**base))
        # "the impact of h and p flattens out beyond a point"
        by_h = [ratio(**(base | {"h": h})) for h in (1, 2, 3, 4)]
        self.assertGreaterEqual(by_h[0] - by_h[1], by_h[2] - by_h[3])

    def test_mu_terms_are_reported_and_sum_to_inverse_ratio(self):
        result = model.mesh_model(**PAPER_DEFAULT)
        self.assertAlmostEqual(
            sum(result["mu_clipped"].values()),
            1 / result["mesh_oversubscription_ratio"],
        )
        self.assertAlmostEqual(result["mu"]["2"], 64 / 1000)

    def test_small_fabric_is_flagged_out_of_regime(self):
        checks = model.regime(n=12, d=3, p=2, h=1)
        self.assertFalse(checks["degree_ok"])
        self.assertFalse(checks["in_regime"])

    def test_d_over_n_flags_dense_fabric_that_passes_stated_bounds(self):
        checks = model.regime(n=20, d=16, p=2, h=1)
        self.assertTrue(checks["degree_ok"] and checks["p_ok"])
        self.assertFalse(checks["d_over_n_ok"])
        self.assertFalse(checks["in_regime"])
        # Out-of-regime values are still computed, never rejected.
        self.assertIsNotNone(ratio(n=20, d=16, p=2, h=1))

    def test_rejects_invalid_parameters(self):
        with self.assertRaises(ValueError):
            model.mesh_model(n=10, d=10, p=2, h=1)
        with self.assertRaises(ValueError):
            model.mesh_model(n=10, d=3, p=0, h=1)

    def test_end_to_end_multiplies_tor_ratio_and_floors_at_one(self):
        mesh = ratio(**PAPER_DEFAULT)
        result = model.predict(**PAPER_DEFAULT, tor_ratio=2.0)
        self.assertAlmostEqual(
            result["end_to_end_oversubscription_ratio"], 2.0 * mesh
        )
        tiny = model.predict(**PAPER_DEFAULT, tor_ratio=0.01)
        self.assertEqual(tiny["end_to_end_oversubscription_ratio"], 1.0)


class RunnerTests(unittest.TestCase):
    def test_registered_as_static_routing_experiment(self):
        definition = EXPERIMENTS["RNG oversubscription model"]
        self.assertFalse(definition["requires_network"])
        self.assertTrue(definition["needs_routing"])

    def test_run_reads_n_d_and_tor_ratio_from_topology(self):
        topology = rng.build_topology(
            n=12, d=3, hosts_per_switch=3, host_link_mbps=10,
            fabric_link_mbps=10 / 3, seed=1,
        )
        with tempfile.TemporaryDirectory() as output_dir:
            result = model.run(topology, output_dir, SPRAYPOINT)
            written = json.loads(
                (Path(output_dir) / result["json_file"]).read_text()
            )
        self.assertEqual((result["n"], result["d"]), (12, 3))
        self.assertEqual((result["p"], result["h"]), (2, 1))
        self.assertAlmostEqual(result["tor_oversubscription_ratio"], 3.0)
        self.assertEqual(
            written["mesh_oversubscription_ratio"],
            result["mesh_oversubscription_ratio"],
        )

    def test_run_rejects_non_spraypoint_routing(self):
        topology = rng.build_topology()
        with tempfile.TemporaryDirectory() as output_dir:
            with self.assertRaises(ValueError):
                model.run(
                    topology, output_dir,
                    {"name": "ECMP shortest path", "parameters": {}},
                )

    def test_run_rejects_non_rng_topology(self):
        with tempfile.TemporaryDirectory() as output_dir:
            with self.assertRaises(ValueError):
                model.run(generalized_fat_tree.build_topology(), output_dir, SPRAYPOINT)


if __name__ == "__main__":
    unittest.main()
