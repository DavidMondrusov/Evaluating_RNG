import unittest

from routing.ecmp import (
    BRIDGES_PER_TRANSACTION,
    PROTOCOLS_WITH_15,
    _configure_bridges,
    _run,
    bundle_lines,
    check_seeded,
    hash_basis,
    seeded_group,
)


class FakeSwitch:
    name = "s1"

    def cmd(self, command):
        return "ovs error: bridge not found\n__rc=1\n"


class EcmpCommandTests(unittest.TestCase):
    def test_command_failure_is_reported(self):
        with self.assertRaisesRegex(RuntimeError, "s1: ovs error: bridge not found"):
            _run(FakeSwitch(), "ovs-ofctl show s1")


class FakeResult:
    def __init__(self, returncode=0, stdout=""):
        self.returncode = returncode
        self.stdout = stdout


class BridgeConfigurationTests(unittest.TestCase):
    def test_all_bridges_share_one_transaction(self):
        calls = []
        _configure_bridges(
            ["s1", "s2"], run=lambda args, **_: calls.append(args) or FakeResult()
        )
        self.assertEqual(
            calls,
            [[
                "ovs-vsctl",
                "--", "set", "bridge", "s1", "protocols=OpenFlow13,OpenFlow14",
                "--", "set-fail-mode", "s1", "secure",
                "--", "del-controller", "s1",
                "--", "set", "bridge", "s2", "protocols=OpenFlow13,OpenFlow14",
                "--", "set-fail-mode", "s2", "secure",
                "--", "del-controller", "s2",
            ]],
        )

    def test_large_fabrics_are_split_into_bounded_transactions(self):
        calls = []
        bridges = [f"s{i}" for i in range(1, BRIDGES_PER_TRANSACTION + 2)]
        _configure_bridges(
            bridges, run=lambda args, **_: calls.append(args) or FakeResult()
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][4], f"s{BRIDGES_PER_TRANSACTION + 1}")

    def test_failure_is_reported(self):
        with self.assertRaisesRegex(RuntimeError, 'no row "s9"'):
            _configure_bridges(
                ["s9"],
                run=lambda args, **_: FakeResult(1, 'ovs-vsctl: no row "s9"'),
            )


class DumpSwitch:
    name = "s1"

    def __init__(self, dump):
        self.dump = dump

    def cmd(self, command):
        return self.dump + "\n__rc=0\n"


class PerSwitchHashTests(unittest.TestCase):
    """Optional per_switch_hash: each switch seeds its select-group hash."""

    def test_basis_is_deterministic_nonzero_and_per_switch(self):
        self.assertEqual(hash_basis("s1"), hash_basis("s1"))
        self.assertNotEqual(hash_basis("s1"), hash_basis("s2"))
        self.assertTrue(0 < hash_basis("s1") < 2 ** 32)

    def test_seeded_group_adds_hash_basis_once(self):
        spec = "group_id=1,type=select,bucket=actions=output:1"
        seeded = seeded_group(spec, 7)
        self.assertEqual(
            seeded,
            "group_id=1,type=select,selection_method=hash,"
            "selection_method_param=7,fields(ip_src,ip_dst,udp_src,udp_dst),"
            "bucket=actions=output:1",
        )
        self.assertEqual(seeded_group(seeded, 9), seeded)
        indirect = "group_id=2,type=indirect,bucket=actions=output:1"
        self.assertEqual(seeded_group(indirect, 7), indirect)

    def test_bundle_lines_unchanged_without_basis(self):
        lines = bundle_lines({(2, 3): 1}, ["priority=100,actions=group:1"])
        self.assertIn(
            "group add group_id=1,type=select,"
            "bucket=actions=output:2,bucket=actions=output:3",
            lines,
        )

    def test_bundle_lines_seed_groups_with_basis(self):
        lines = bundle_lines({(2, 3): 1}, [], basis=5)
        self.assertIn("selection_method_param=5,", lines[3])

    def test_bridges_can_enable_openflow15(self):
        calls = []
        _configure_bridges(
            ["s1"],
            run=lambda args, **_: calls.append(args) or FakeResult(),
            protocols=PROTOCOLS_WITH_15,
        )
        self.assertIn(f"protocols={PROTOCOLS_WITH_15}", calls[0])

    def test_check_seeded_fails_if_a_group_lost_its_basis(self):
        # OpenFlow 1.3/1.4 silently drop selection_method: must be caught.
        dump = (
            " group_id=1,type=select,selection_method=dp_hash,"
            "selection_method_param=5,bucket=actions=output:1\n"
            " group_id=2,type=select,bucket=actions=output:2"
        )
        with self.assertRaisesRegex(RuntimeError, "1 of 2 select groups"):
            check_seeded(DumpSwitch(dump))
        self.assertEqual(check_seeded(DumpSwitch(dump.splitlines()[0])), 1)


class PerSwitchHashConfigTests(unittest.TestCase):
    def config(self, routing):
        return {
            "topology": {"name": "RNG random graph",
                         "parameters": {"n": 12, "d": 3}},
            "routing": routing,
            "traffic": {"name": "Matching host pairs", "seed": 1},
            "experiments": [{"name": "Static topology analysis"}],
        }

    def normalize(self, routing):
        import run_experiment as rx

        return rx.normalize_run_config(self.config(routing), "t")["routing"]

    def test_absent_by_default_so_results_keep_their_shape(self):
        self.assertNotIn(
            "per_switch_hash",
            self.normalize({"name": "Spraypoint"})["parameters"],
        )
        self.assertEqual(
            self.normalize({"name": "ECMP shortest path"})["parameters"], {}
        )

    def test_accepted_for_both_routings(self):
        for name in ("Spraypoint", "ECMP shortest path"):
            routing = self.normalize(
                {"name": name, "parameters": {"per_switch_hash": True}}
            )
            self.assertIs(routing["parameters"]["per_switch_hash"], True)

    def test_rejects_non_boolean(self):
        with self.assertRaisesRegex(ValueError, "true or false"):
            self.normalize(
                {"name": "Spraypoint", "parameters": {"per_switch_hash": 1}}
            )

    def test_not_passed_to_the_spraypoint_protocol(self):
        from routing.spraypoint import protocol_parameters

        self.assertEqual(
            protocol_parameters({"p": 4, "per_switch_hash": True}), {"p": 4}
        )

    def test_lp_and_path_length_accept_it(self):
        from experiments.oversub_tests import max_concurrent_flow as mcf
        from experiments import path_length
        from topologies import rng

        topology = rng.build_topology(n=12, d=3, hosts_per_switch=1, seed=1)
        routing = {"name": "Spraypoint",
                   "parameters": {"p": 2, "h": 1, "per_switch_hash": True}}
        result = mcf.analyze(topology, routing, matchings=1, traffic="pairs",
                             modes=["spraypoint"])
        self.assertEqual(len(result["rows"]), 1)
        self.assertTrue(path_length.analyze(topology, routing["parameters"]))


if __name__ == "__main__":
    unittest.main()
