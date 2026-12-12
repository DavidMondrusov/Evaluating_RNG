"""Binary search for the passing rate divisor (no root, no Mininet).

Run from the repo root:
    python3 -m unittest tests/test_rate_binary_search.py -v
"""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import run_experiment as rx
from experiments.oversub_tests import rate_binary_search
from topologies import rng


IDLE = {"avg_rtt_ms": 1.0}
CAPACITY_FRACTION = 1 / 4.5  # every flow can carry 1/4.5 of the host rate
# A divisor passes when a flow delivers 95% of what it offers.
LIMIT = 4.5 * 0.95


def run_search(
    traffic="Matching host pairs", repetitions=1, max_doublings=6, **extra
):
    topology = rng.build_topology(n=12, d=3, hosts_per_switch=1, seed=1)
    calls = []

    def run_flows(net, flows, host_names, duration, log_file, idle, **kwargs):
        calls.append({"flows": flows, **kwargs})
        cap = 10 * CAPACITY_FRACTION
        return {
            flow_id: (min(demand, cap), demand, IDLE, IDLE, None)
            for flow_id, (_, _, demand) in flows.items()
        }

    with tempfile.TemporaryDirectory() as output_dir, mock.patch.object(
        rate_binary_search.iperf, "run_flows_concurrently", run_flows
    ), mock.patch.object(
        rate_binary_search.iperf, "measure_idle", lambda *args: {}
    ), redirect_stdout(io.StringIO()):
        result = rate_binary_search.run(
            None,
            None,
            {},
            topology,
            duration_seconds=1,
            active_fraction=1.0,
            matrix_repetitions=repetitions,
            delivery_threshold=0.95,
            tolerance=0.05,
            max_doublings=max_doublings,
            traffic_name=traffic,
            traffic_builder=rx.TRAFFIC_MODELS[traffic]["builder"],
            traffic_parameters={"seed": 1},
            output_dir=output_dir,
            **extra,
        )
        csv_lines = (
            Path(output_dir) / "rate-binary-search.csv"
        ).read_text().splitlines()
    return result, calls, csv_lines


def scripted(answers):
    """Return a `passes` function that replays answers and records divisors."""
    asked = []
    answers = iter(answers)

    def passes(divisor):
        asked.append(divisor)
        return next(answers)

    return passes, asked


class SearchTests(unittest.TestCase):
    def test_narrows_to_the_tolerance(self):
        asked = []

        def passes(divisor):
            asked.append(divisor)
            return divisor >= 9.3

        passing, failing = rate_binary_search.search(passes, 1.0, 0.05, 64.0)
        self.assertGreaterEqual(passing, 9.3)
        self.assertLess(failing, 9.3)
        self.assertLessEqual(passing, failing * 1.05)
        self.assertEqual(asked[:5], [1.0, 2.0, 4.0, 8.0, 16.0])
        # The last measurement repeats the passing divisor.
        self.assertEqual(asked[-1], passing)
        self.assertEqual(asked.count(passing), 2)

    def test_passing_at_the_start_is_measured_twice(self):
        passes, asked = scripted([True, True])
        self.assertEqual(
            rate_binary_search.search(passes, 3.0, 0.05, 192.0), (3.0, None)
        )
        self.assertEqual(asked, [3.0, 3.0])

    def test_a_divisor_that_fails_when_repeated_is_not_the_result(self):
        # 2 passes once and fails when repeated; 4 then passes twice.
        passes, asked = scripted([False, True, False, True, True])
        self.assertEqual(
            rate_binary_search.search(passes, 1.0, 1.0, 64.0), (4.0, 2.0)
        )
        self.assertEqual(asked, [1.0, 2.0, 2.0, 4.0, 4.0])

    def test_a_tolerance_finer_than_the_rounding_ends(self):
        asked = []

        def passes(divisor):
            asked.append(divisor)
            return divisor >= 1.004

        passing, failing = rate_binary_search.search(passes, 1.0, 0.001, 64.0)
        self.assertEqual((passing, failing), (1.01, 1.0))
        self.assertLess(len(asked), 20)

    def test_gives_up_when_the_repeats_keep_failing(self):
        # 4 passes once, then every repeat and every higher divisor fails.
        passes, asked = scripted([False, False, True] + [False] * 10)
        self.assertEqual(
            rate_binary_search.search(passes, 1.0, 1.0, 8.0), (None, 8.0)
        )
        self.assertEqual(asked, [1.0, 2.0, 4.0, 4.0, 8.0])

    def test_never_passing_gives_no_divisor(self):
        passes, asked = scripted([False] * 10)
        self.assertEqual(
            rate_binary_search.search(passes, 1.0, 0.05, 8.0), (None, 8.0)
        )
        self.assertEqual(asked, [1.0, 2.0, 4.0, 8.0])


class HostLinkDivisorTests(unittest.TestCase):
    def test_matching_fits_the_host_links(self):
        flows = {1: ("a", "b", 10.0), 2: ("b", "a", 10.0)}
        self.assertEqual(
            rate_binary_search.host_link_divisor(flows, {"a": 10.0, "b": 10.0}),
            1.0,
        )

    def test_many_senders_to_one_host(self):
        flows = {
            index: (f"h{index}", "hub", 10.0) for index in range(1, 12)
        }
        capacities = {"hub": 10.0, **{f"h{i}": 10.0 for i in range(1, 12)}}
        self.assertEqual(
            rate_binary_search.host_link_divisor(flows, capacities), 11.0
        )


class RunTests(unittest.TestCase):
    def test_finds_the_limit_within_the_tolerance(self):
        result, calls, csv_lines = run_search()
        matrix = result["matrices"][0]
        self.assertEqual(matrix["host_link_divisor"], 1.0)
        self.assertGreaterEqual(matrix["passing_divisor"], LIMIT)
        self.assertLessEqual(matrix["passing_divisor"], LIMIT * 1.05)
        self.assertLess(matrix["failing_divisor"], LIMIT)
        self.assertEqual(result["passing_divisor"], matrix["passing_divisor"])
        self.assertEqual(matrix["measurements"], len(calls))
        self.assertEqual(len(csv_lines), len(calls) + 1)

    def test_hub_starts_at_the_host_link_divisor(self):
        result, calls, _ = run_search(traffic="Hub")
        matrix = result["matrices"][0]
        # 11 switches with one host each send to the hub's one host.
        self.assertEqual(matrix["host_link_divisor"], 11.0)
        first = calls[0]["flows"]
        self.assertAlmostEqual(
            sum(demand for _, _, demand in first.values()), 10.0
        )
        # Every flow already fits at that divisor, so it is the result.
        self.assertEqual(matrix["passing_divisor"], 11.0)
        self.assertIsNone(matrix["failing_divisor"])

    def test_worst_matrix_sets_the_divisor(self):
        result, _, _ = run_search(repetitions=2)
        self.assertEqual(len(result["matrices"]), 2)
        self.assertEqual(
            result["passing_divisor"],
            max(matrix["passing_divisor"] for matrix in result["matrices"]),
        )

    def test_streams_per_flow_is_passed_to_iperf(self):
        _, calls, _ = run_search(streams_per_flow=16)
        self.assertEqual(calls[0]["streams_per_flow"], 16)

    def test_a_matrix_that_never_passes_gives_no_divisor(self):
        # Two doublings reach divisor 4, below the limit of 4.275.
        result, calls, _ = run_search(max_doublings=2)
        self.assertIsNone(result["passing_divisor"])
        self.assertIsNone(result["matrices"][0]["passing_divisor"])
        self.assertEqual(result["matrices"][0]["failing_divisor"], 4.0)
        self.assertEqual(len(calls), 3)

    def test_no_flows_need_no_slowdown(self):
        self.assertEqual(rate_binary_search.host_link_divisor({}, {}), 1.0)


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
                {"name": "Oversubscription binary search", **experiment}
            ],
        }

    def test_registered_with_defaults(self):
        config = rx.normalize_run_config(self.config(), "test")
        parameters = config["experiments"][0]["parameters"]
        self.assertEqual(parameters["tolerance"], 0.05)
        self.assertEqual(parameters["delivery_threshold"], 0.95)
        self.assertEqual(parameters["max_doublings"], 6)

    def test_baseline_config_is_valid(self):
        runs = rx.load_config(
            Path(__file__).resolve().parent.parent
            / "configs/experiment-config.binary-search-baseline.json"
        )
        self.assertEqual(len(runs), 16)
        self.assertEqual(len({run["name"] for run in runs}), 16)
        # Every run has the same queue length, except the last one, which
        # repeats the first with the RNG builder's default.
        queues = [run["topology"]["parameters"]["buffer_packets"] for run in runs]
        self.assertEqual(queues, [1000] * 15 + [50])
        for run in runs:
            experiment = run["experiments"][0]
            self.assertEqual(experiment["name"], "Oversubscription binary search")
            self.assertEqual(experiment["parameters"]["tolerance"], 0.05)

    def test_rejects_bad_parameters(self):
        for bad in (
            {"tolerance": 0},
            {"tolerance": 2},
            {"max_doublings": 0},
            {"delivery_threshold": 0},
            {"active_fraction": 1.5},
            {"streams_per_flow": 0},
            {"rate_divisors": [2, 4]},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    rx.normalize_run_config(self.config(**bad), "test")


if __name__ == "__main__":
    unittest.main()
