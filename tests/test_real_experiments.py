"""Integration tests that run the real experiment runners.

The default suite mocks Mininet. These tests exercise the real code paths:

* the 8-run static failure config, without root;
* one real load sweep, one real failure sweep, and one real per-flow probe on
  a small RNG topology, with root and ``RUN_REAL_MININET=1``.

The network tests assert output shape and invariants (completed status, flow
counts, valid flags, required columns, no ``inf``), not exact Mbps. Exact
throughput is timing- and hash-dependent and would make the suite flaky.

Run the network subset with:

    sudo env RUN_REAL_MININET=1 ~/mininet-env/bin/python3 \\
        -m unittest tests.test_real_experiments -v
"""

import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from mininet.clean import cleanup

import run_experiment as rx

ROOT = Path(__file__).resolve().parents[1]
STATIC_CONFIG = ROOT / "configs/experiment-config.failure-static.json"


def _rng_topology():
    return {
        "name": "RNG random graph",
        "parameters": {
            "n": 6,
            "d": 3,
            "hosts_per_switch": 1,
            "host_link_mbps": 5,
            "fabric_link_mbps": 10,
            "seed": 1,
        },
    }


def _config(traffic, experiment):
    return rx.normalize_run_config(
        {
            "topology": _rng_topology(),
            "routing": {"name": "ECMP shortest path"},
            "traffic": traffic,
            "experiments": [experiment],
        },
        "real integration test",
    )


def _base_run(experiment):
    return _config(
        {"name": "Matching host pairs", "demand_mbps": 1.0, "seed": 1},
        experiment,
    )


def _read_csv(path):
    with path.open() as csv_file:
        return list(csv.DictReader(csv_file))


class RealStaticConfigTests(unittest.TestCase):
    def test_failure_static_config_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Own lock file, so a real run on the machine doesn't block this.
            with mock.patch.object(rx, "RESULTS_ROOT", Path(tmp) / "results"), \
                    mock.patch.object(rx.run_lock, "LOCK_PATH", Path(tmp) / "lock"):
                with redirect_stdout(io.StringIO()):
                    code = rx.main(["--config", str(STATIC_CONFIG)])
            batches = sorted((Path(tmp) / "results").glob("batch-*"))
            self.assertEqual(code, 0)
            self.assertEqual(len(batches), 1)
            runs = sorted(p for p in batches[0].iterdir() if p.is_dir())
            self.assertEqual(len(runs), 8)
            collected = []
            for run_dir in runs:
                summary = json.loads((run_dir / "results.json").read_text())
                rows = _read_csv(run_dir / "failure-summary.csv")
                text = (run_dir / "failure-summary.csv").read_text()
                collected.append(
                    (
                        run_dir.name,
                        summary,
                        rows,
                        text,
                        (run_dir / "failure-pairs.csv").exists(),
                    )
                )
        for name, summary, rows, text, has_pairs in collected:
            self.assertEqual(summary["status"], "completed", name)
            self.assertEqual(
                summary["experiments"][0]["name"], "Static failure test"
            )
            self.assertEqual(len(rows), 6, name)
            self.assertEqual(rows[0]["failure_id"], "baseline")
            self.assertNotIn("inf", text)
            self.assertTrue(has_pairs, name)


@unittest.skipUnless(
    os.geteuid() == 0 and os.environ.get("RUN_REAL_MININET") == "1",
    "set RUN_REAL_MININET=1 and run as root for real Mininet tests",
)
class RealNetworkExperimentTests(unittest.TestCase):
    def setUp(self):
        cleanup()
        self.results = tempfile.TemporaryDirectory()
        self.addCleanup(self.results.cleanup)

    def tearDown(self):
        cleanup()

    def _run(self, config):
        with mock.patch.object(
            rx,
            "RESULTS_ROOT",
            Path(self.results.name) / "results",
        ):
            with redirect_stdout(io.StringIO()):
                run_dir = rx.run_experiment(
                    config, config_source="integration"
                )
        summary = json.loads((run_dir / "results.json").read_text())
        return run_dir, summary

    def test_real_load_sweep_rng(self):
        run_dir, summary = self._run(
            _base_run(
                {
                    "name": "Load sweep",
                    "duration_seconds": 1,
                    "active_fractions": [1.0],
                    "matrix_repetitions": 1,
                }
            )
        )
        self.assertEqual(summary["status"], "completed")
        experiment = summary["experiments"][0]
        self.assertEqual(experiment["name"], "Load sweep")
        rows = _read_csv(run_dir / "load-sweep.csv")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(float(row["active_fraction"]), 1.0)
        self.assertEqual(int(row["active_leaf_count"]), 6)
        # 6 leaves -> 3 matching pairs, each sent both ways, 1 host per leaf.
        self.assertEqual(int(row["flow_count"]), 6)
        valid = row["valid"].lower()
        self.assertIn(valid, {"0", "1", "true", "false"})
        if valid in {"1", "true"}:
            self.assertGreater(float(row["oversubscription_ratio"]), 0)
        self.assertNotIn("inf", (run_dir / "load-sweep.csv").read_text())

    def test_real_failure_sweep_rng(self):
        run_dir, summary = self._run(
            _base_run(
                {
                    "name": "Failure sweep",
                    "duration_seconds": 1,
                    "active_fractions": [1.0],
                    "matrix_repetitions": 1,
                    "failure_mode": "random_links",
                    "link_scope": "uplink",
                    "failure_count": 1,
                    "failure_sets": 1,
                    "failure_set_index": 0,
                    "failure_seed": 1,
                }
            )
        )
        self.assertEqual(summary["status"], "completed")
        experiment = summary["experiments"][0]
        self.assertEqual(experiment["name"], "Failure sweep")
        self.assertEqual(
            experiment["failure"]["failure_id"], "random_links-01"
        )
        self.assertEqual(
            len(experiment["failure"]["failed_elements"]), 1
        )
        rows = _read_csv(run_dir / "load-sweep.csv")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["failure_id"], "random_links-01")
        # 6 leaves -> 3 matching pairs, both directions, 1 host per leaf.
        self.assertEqual(int(rows[0]["flow_count"]), 6)
        self.assertNotIn("inf", (run_dir / "load-sweep.csv").read_text())

    def test_real_per_flow_probe_rng(self):
        config = _config(
            {
                "name": "Uniform random host pairs",
                "flow_count": 2,
                "demand_mbps": 1.0,
                "seed": 1,
            },
            {
                "name": "UDP per-flow probe",
                "duration_seconds": 1,
                "concurrent": True,
            },
        )
        run_dir, summary = self._run(config)
        self.assertEqual(summary["status"], "completed")
        experiment = summary["experiments"][0]
        self.assertEqual(experiment["name"], "UDP per-flow probe")
        self.assertEqual(experiment["flow_count"], 2)
        rows = _read_csv(run_dir / "iperf.csv")
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(float(row["offered_mbps"]), 1.0)
            self.assertEqual(row["flow_failed"].lower(), "false")
            self.assertGreater(float(row["server_received_rate"]), 0)
            self.assertIn("loaded_ping_avg_rtt_ms", row)
            self.assertIn("loaded_ping_packet_loss_percent", row)
