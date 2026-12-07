import tempfile
import unittest
from pathlib import Path

from experiments.iperf import compress_log, open_log


class LogCompressionTests(unittest.TestCase):
    def test_compress_replaces_log_and_reads_back(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "rate-search.log"
            text = "--- Flow 1 client output ---\n{\"end\": {}}\n" * 1000
            log.write_text(text, encoding="utf-8")

            packed = compress_log(log)

            self.assertEqual(packed.name, "rate-search.log.gz")
            self.assertFalse(log.exists())
            self.assertEqual(
                sorted(p.name for p in Path(directory).iterdir()),
                ["rate-search.log.gz"],
            )
            self.assertLess(packed.stat().st_size, len(text) / 10)
            # Readers may still ask for the plain name.
            with open_log(log) as handle:
                self.assertEqual(handle.read(), text)
            with open_log(packed) as handle:
                self.assertEqual(handle.read(), text)

    def test_open_log_reads_plain_logs(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "load-sweep.log"
            log.write_text("plain\n", encoding="utf-8")
            with open_log(log) as handle:
                self.assertEqual(handle.read(), "plain\n")


if __name__ == "__main__":
    unittest.main()
