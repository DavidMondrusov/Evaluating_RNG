"""Rate search: real-traffic oversubscription ratio (no root, no Mininet).

Run from the repo root:
    python3 -m unittest tests/test_rate_search.py -v
"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import run_experiment as rx
from experiments.oversub_tests import rate_search
from topologies import rng


IDLE = {"avg_rtt_ms": 1.0}
CAPACITY_FRACTION = 1 / 4.5  # every pair can carry 1/4.5 of the host rate


def fake_network(failing=()):
    calls = []

    def run_flows(net, flows, host_names, duration, log_file, idle, **kwargs):
        calls.append({"flows": flows, **kwargs})
        measured = {}
        for flow_id, (source, _, demand) in flows.items():
            cap = 10 * CAPACITY_FRACTION
            if flow_id in failing:
                measured[flow_id] = (0.0, demand, IDLE, IDLE, "lost handshake")
            else:
                measured[flow_id] = (min(demand, cap), demand, IDLE, IDLE, None)
        return measured

    return calls, run_flows


def run_search(divisors=(2, 3, 4, 5, 6, 8), repetitions=1, failing=(), **extra):
    topology = rng.build_topology(n=12, d=3, hosts_per_switch=1, seed=1)
    calls, run_flows = fake_network(failing)
    with tempfile.TemporaryDirectory() as output_dir, mock.patch.object(
        rate_search.iperf, "run_flows_concurrently", run_flows
    ), mock.patch.object(
        rate_search.iperf, "measure_idle", lambda *args: {}
    ), redirect_stdout(io.StringIO()):
        result = rate_search.run(
            None,
            None,
            {},
            topology,
            duration_seconds=1,
            active_fraction=1.0,
            matrix_repetitions=repetitions,
            rate_divisors=list(divisors),
            delivery_threshold=0.95,
            traffic_name="Matching host pairs",
            traffic_builder=rx.TRAFFIC_MODELS["Matching host pairs"]["builder"],
            traffic_parameters={"seed": 1},
            output_dir=output_dir,
            **extra,
        )
        csv_text = (Path(output_dir) / "rate-search.csv").read_text()
    return result, calls, csv_text


class RateSearchTests(unittest.TestCase):
    def test_finds_smallest_passing_divisor_and_estimate(self):
        result, _, _ = run_search()
        self.assertEqual(result["passing_divisor"], 5)
        self.assertAlmostEqual(result["estimated_ratio"], 4.5)
        self.assertTrue(result["all_matrices_passed"])

    def test_each_divisor_scales_every_flow(self):
        _, calls, _ = run_search(divisors=(2, 4))
        full = calls[0]["flows"]
        quarter = calls[1]["flows"]
        for flow_id, (_, _, demand) in full.items():
            self.assertAlmostEqual(quarter[flow_id][2], demand / 2)

    def test_matching_uses_every_switch_at_full_fraction(self):
        _, calls, _ = run_search(divisors=(4,))
        flows = calls[0]["flows"]
        self.assertEqual(len(flows), 12)
        self.assertAlmostEqual(
            sum(demand for _, _, demand in flows.values()), 12 * 10 / 4
        )

    def test_failed_flow_fails_the_divisor(self):
        result, _, csv_text = run_search(divisors=(5, 8), failing={1})
        self.assertIsNone(result["passing_divisor"])
        self.assertFalse(result["all_matrices_passed"])
        self.assertIsNone(result["estimated_ratio"])
        self.assertIn("rate_divisor", csv_text.splitlines()[0])

    def test_never_passing_means_ratio_above_tested_range(self):
        result, _, _ = run_search(divisors=(2, 3, 4))
        self.assertIsNone(result["passing_divisor"])
        self.assertFalse(result["all_matrices_passed"])
        # The estimate still works without a pass.
        self.assertAlmostEqual(result["estimated_ratio"], 4.5)

    def test_worst_matrix_sets_the_ratio(self):
        result, _, _ = run_search(repetitions=2)
        self.assertEqual(len(result["matrices"]), 2)
        self.assertEqual(result["passing_divisor"], 5)

    def test_volume_counts_a_lossless_flow_whose_iperf_rate_looks_low(self):
        # Seen in Mininet: 512 packets sent, 512 arrived, but iperf divided by
        # 5.4 s instead of 5 s and reported 94% of the offered rate.
        flows = {1: ("a", "b", 0.625)}
        lossless = 0.625e6 * 5 / 8 * 1.024  # bytes, a bit more than asked
        measured = {1: (0.59, 0.59, IDLE, IDLE, None, lossless)}
        by_rate = rate_search._row(1, 1, 16, flows, measured, {}, 0.95)
        by_volume = rate_search._row(1, 1, 16, flows, measured, {}, 0.95, 5)
        self.assertFalse(by_rate["passed"])
        self.assertTrue(by_volume["passed"])
        self.assertEqual(by_volume["worst_pair_fraction"], 1.0)

    def test_volume_shows_real_loss(self):
        flows = {1: ("a", "b", 1.0)}
        half = 1e6 * 5 / 8 / 2
        measured = {1: (0.5, 1.0, IDLE, IDLE, None, half)}
        row = rate_search._row(1, 1, 4, flows, measured, {}, 0.95, 5)
        self.assertAlmostEqual(row["worst_pair_fraction"], 0.5)
        self.assertFalse(row["passed"])

    def test_streams_per_flow_is_passed_to_iperf(self):
        _, calls, _ = run_search(divisors=(4,), streams_per_flow=16)
        self.assertEqual(calls[0]["streams_per_flow"], 16)
        _, calls, _ = run_search(divisors=(4,))
        self.assertNotIn("streams_per_flow", calls[0])


class ReceivedBytesTests(unittest.TestCase):
    def sample(self, packets=512, lost=0):
        # Shape of iperf3 3.9 -J --get-server-output (UDP server bytes = 0).
        return {
            "end": {"sum": {"seconds": 5.4, "bytes": 399872, "packets": 512}},
            "server_output_json": {"end": {"sum": {
                "bytes": 0, "packets": packets, "lost_packets": lost,
            }}},
        }

    def test_uses_packet_counts_and_datagram_size(self):
        self.assertEqual(rate_search.iperf._received_bytes(self.sample()), 399872)
        self.assertEqual(
            rate_search.iperf._received_bytes(self.sample(packets=496, lost=8)),
            488 * 781,
        )

    def test_unknown_shape_gives_none(self):
        self.assertIsNone(rate_search.iperf._received_bytes({"end": {}}))


class RunnerConfigTests(unittest.TestCase):
    def config(self, **experiment):
        return {
            "topology": {
                "name": "RNG random graph",
                "parameters": {"n": 12, "d": 3},
            },
            "routing": {"name": "Spraypoint"},
            "traffic": {"name": "Matching host pairs", "seed": 1},
            "experiments": [
                {"name": "Oversubscription rate search", **experiment}
            ],
        }

    def test_registered_with_defaults(self):
        config = rx.normalize_run_config(self.config(), "test")
        parameters = config["experiments"][0]["parameters"]
        self.assertEqual(parameters["rate_divisors"], [2, 3, 4, 5, 6, 8])
        self.assertEqual(parameters["delivery_threshold"], 0.95)
        self.assertEqual(parameters["streams_per_flow"], 1)

    def test_rejects_bad_parameters(self):
        for bad in (
            {"rate_divisors": []},
            {"rate_divisors": [0.5]},
            {"delivery_threshold": 0},
            {"active_fraction": 1.5},
            {"streams_per_flow": 0},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    rx.normalize_run_config(self.config(**bad), "test")


if __name__ == "__main__":
    unittest.main()
