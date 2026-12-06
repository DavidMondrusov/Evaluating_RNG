import io
import tempfile
import unittest
from pathlib import Path

from experiments import run_lock


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class RunLockTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "experiment.lock"

    def tearDown(self):
        self.directory.cleanup()

    def test_free_lock_runs_and_records_holder(self):
        self.assertIsNone(run_lock.run_in_progress(self.path))
        with run_lock.experiment_lock("a.json", path=self.path):
            holder = run_lock.run_in_progress(self.path)
            self.assertEqual(holder["config"], "a.json")
            self.assertIn("pid", holder)
        # Released (and cleared) afterwards.
        self.assertIsNone(run_lock.run_in_progress(self.path))
        self.assertEqual(run_lock.read_holder(self.path), {})

    def test_second_run_refuses_without_wait(self):
        with run_lock.experiment_lock("first.json", path=self.path):
            with self.assertRaises(run_lock.RunInProgress) as busy:
                with run_lock.experiment_lock("second.json", path=self.path):
                    self.fail("must not start while the first run holds the lock")
        message = str(busy.exception)
        self.assertIn("first.json", message)
        self.assertIn("--wait", message)

    def test_wait_reports_repeatedly_then_starts(self):
        clock, out = FakeClock(), io.StringIO()
        first = run_lock.experiment_lock("first.json", path=self.path)
        first.__enter__()
        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            clock.now += seconds
            if clock.now >= 200:  # the first run finishes after 200 s
                first.__exit__(None, None, None)

        ran = False
        with run_lock.experiment_lock(
            "second.json", wait=True, path=self.path, poll_seconds=5,
            report_seconds=60, out=out, sleep=sleep, clock=clock,
        ):
            ran = True
            self.assertEqual(
                run_lock.read_holder(self.path)["config"], "second.json"
            )
        self.assertTrue(ran)
        text = out.getvalue()
        self.assertEqual(text.count("Waiting for"), 1)
        self.assertIn("first.json", text)
        # One "still waiting" line per minute: at 60, 120 and 180 s.
        self.assertEqual(text.count("Still waiting"), 3)
        self.assertIn("Starting ours", text)
        self.assertEqual(set(sleeps), {5})

    def test_lock_released_when_body_raises(self):
        with self.assertRaises(ValueError):
            with run_lock.experiment_lock("a.json", path=self.path):
                raise ValueError("run crashed")
        with run_lock.experiment_lock("b.json", path=self.path):
            pass


if __name__ == "__main__":
    unittest.main()
