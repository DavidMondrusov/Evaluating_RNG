import os
import subprocess
import tempfile
import time
import unittest

from experiments.iperf import StartGate, run_flows_concurrently


class StartGateTests(unittest.TestCase):
    def test_commands_wait_until_release_then_all_run(self):
        gate = StartGate()
        try:
            processes = [
                subprocess.Popen(
                    gate.wrap(["echo", f"flow {index}"]),
                    stdout=subprocess.PIPE, text=True,
                )
                for index in range(20)
            ]
            time.sleep(0.5)
            self.assertTrue(all(p.poll() is None for p in processes))

            gate.release()
            outputs = [p.communicate(timeout=5)[0] for p in processes]
            self.assertEqual(outputs, [f"flow {i}\n" for i in range(20)])
        finally:
            gate.close()

    def test_command_launched_after_release_does_not_wait(self):
        gate = StartGate()
        try:
            gate.release()
            output = subprocess.run(
                gate.wrap(["echo", "late"]), capture_output=True, text=True,
                timeout=5,
            ).stdout
            self.assertEqual(output, "late\n")
        finally:
            gate.close()

    def test_close_removes_fifo_and_frees_waiters(self):
        gate = StartGate()
        waiting = subprocess.Popen(gate.wrap(["true"]))
        path = gate.path
        time.sleep(0.5)  # let the shell reach the FIFO
        gate.close()
        self.assertEqual(waiting.wait(timeout=5), 0)
        self.assertFalse(os.path.exists(path))


class RunnerUsesGateTests(unittest.TestCase):
    def run_with_streams(self, streams_per_flow):
        commands = []

        class FakeProcess:
            def __init__(self, output, running=False, returncode=0):
                self.output, self.running = output, running
                self.returncode = returncode

            def communicate(self, timeout=None):
                return self.output, None

            def poll(self):
                return None if self.running else self.returncode

            def send_signal(self, _signal):
                self.running = False

            def kill(self):
                self.running = False

        class FakeHost:
            def IP(self):
                return "10.0.0.2"

            def popen(self, command, **_kwargs):
                commands.append(command)
                if command[:2] == ["iperf3", "-s"]:
                    return FakeProcess("server output", running=True)
                if "iperf3" in command:
                    # A failed client keeps the test off iperf parsing.
                    return FakeProcess('{"end":{}}', returncode=1)
                return FakeProcess(
                    "1 packets transmitted, 1 received, 0% packet loss\n"
                    "rtt min/avg/max/mdev = 1/1/1/0 ms\n"
                )

        class FakeNetwork:
            def get(self, _name):
                return FakeHost()

        with tempfile.NamedTemporaryFile(mode="w+") as log_file:
            run_flows_concurrently(
                FakeNetwork(), {1: ("s", "d", 1.0)}, {"s": "h1", "d": "h2"},
                5, log_file, {1: {"avg_rtt_ms": 1.0}},
                streams_per_flow=streams_per_flow,
            )
        return [c for c in commands if c[:2] != ["iperf3", "-s"]]

    def test_several_streams_wait_at_the_gate_and_gate_is_cleaned_up(self):
        client, ping = self.run_with_streams(16)
        for command in (client, ping):
            self.assertEqual(command[:3], ["sh", "-c", ': < "$0"; exec "$@"'])
        fifo = client[3]
        self.assertEqual(ping[3], fifo)
        self.assertEqual(client[4], "iperf3")
        self.assertFalse(os.path.exists(fifo))

    def test_single_stream_starts_at_once(self):
        client, ping = self.run_with_streams(1)
        self.assertEqual(client[0], "iperf3")
        self.assertEqual(ping[0], "ping")


if __name__ == "__main__":
    unittest.main()
