"""A run with the same experiment more than once (no root, no Mininet).

Run from the repo root:
    python3 -m unittest tests/test_repeated_experiments.py -v
"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import run_experiment as rx


def run(experiment_names):
    """Run offline experiments and return (folders, results, top-level files)."""
    config = rx.normalize_run_config(
        {
            "name": "repeats",
            "topology": {"name": "Clos fat-tree"},
            "experiments": [{"name": name} for name in experiment_names],
        },
        "test",
    )
    with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
        run_dir = Path(rx.run_experiment(config, results_parent=Path(directory)))
        results = json.loads((run_dir / "results.json").read_text())["experiments"]
        folders = {
            path.name: sorted(file.name for file in path.iterdir())
            for path in run_dir.iterdir()
            if path.is_dir()
        }
        files = sorted(path.name for path in run_dir.iterdir() if path.is_file())
    return folders, results, files


class RepeatedExperimentTests(unittest.TestCase):
    def test_repeats_write_to_their_own_folders(self):
        folders, results, files = run(
            ["Static topology analysis", "Static topology analysis"]
        )
        self.assertEqual(sorted(folders), ["experiment-1", "experiment-2"])
        self.assertTrue(folders["experiment-1"])
        self.assertEqual(folders["experiment-1"], folders["experiment-2"])
        self.assertEqual(
            [result["folder"] for result in results],
            ["experiment-1", "experiment-2"],
        )
        # Nothing of the experiments is left in the run folder itself.
        self.assertFalse(set(files) & set(folders["experiment-1"]))

    def test_a_single_experiment_writes_to_the_run_folder(self):
        folders, results, files = run(["Static topology analysis"])
        self.assertEqual(folders, {})
        self.assertNotIn("folder", results[0])
        self.assertGreater(len(files), 2)


if __name__ == "__main__":
    unittest.main()
