"""Check the emulated-fabric state probe on canned `show bgp l2vpn evpn` and `bridge fdb` data."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest
from unittest import mock

HELPER = Path(__file__).resolve().parents[2] / "test/ansible/roles/evpn_tests/files/emulated_state.py"
SPEC = importlib.util.spec_from_file_location("emulated_state", HELPER)
emulated_state = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(emulated_state)

LOCAL, REMOTE, VNI = "10.0.0.1", "10.0.0.2", 10100
STRETCHES = [{"name": "production", "vlan": 100, "onprem_gateway": "10.42.1.1"}]
WORKLOAD_GATEWAY_IPS = {"production": "10.42.1.2"}
NEIGHBORS = {"relay": {"bgpState": "Idle"}}


def rib(remote_routes=()):
    return {f"{LOCAL}:{VNI}": {f"[3]:[0]:[32]:[{LOCAL}]": {}},
            f"{REMOTE}:{VNI}": {prefix: {} for prefix in remote_routes}}


def row(**fields):
    return {"ifname": f"vxlan{VNI}", "flags": ["self"], **fields}


def down(fdb, remote_routes=()):
    emulated_state.check_session(NEIGHBORS, rib(remote_routes), fdb, "down", "down", "relay",
                                 LOCAL, REMOTE, "cloud", STRETCHES, WORKLOAD_GATEWAY_IPS)


class SessionUpTest(unittest.TestCase):
    def test_gateway_route_uses_the_remote_side(self):
        families = {family: {"advertisedAndReceived": True} for family in ("ipv4Unicast", "l2VpnEvpn")}
        neighbors = {"relay": {"bgpState": "Established",
                               "neighborCapabilities": {"multiprotocolExtensions": families}}}
        path = {"paths": [{"valid": True, "nexthops": [{"ip": REMOTE}]}]}
        for side, gateway in (("onprem", "10.42.1.1"), ("cloud", "10.42.1.2")):
            with self.subTest(side=side):
                routes = rib()
                routes[f"{REMOTE}:{VNI}"] = {
                    f"[3]:[0]:[32]:[{REMOTE}]": path,
                    f"[2]:[0]:[48]:[00:00:00:00:00:01]:[32]:[{gateway}]": path,
                }
                emulated_state.check_session(neighbors, routes, [], "up", "up", "relay", LOCAL, REMOTE,
                                             side, STRETCHES, WORKLOAD_GATEWAY_IPS)


class SessionDownTest(unittest.TestCase):
    def test_withdrawn_routes_and_fdb_pass(self):
        down([row(mac="00:00:00:00:00:00", dst="10.0.0.9"), {"ifname": "eth0", "dst": REMOTE, "flags": []}])

    def test_remote_route_left_in_table_fails(self):
        with self.assertRaisesRegex(ValueError, "routes still present"):
            down([], [f"[3]:[0]:[32]:[{REMOTE}]"])

    def test_fdb_row_to_remote_left_in_kernel_fails(self):
        with self.assertRaisesRegex(ValueError, "FDB rows to 10.0.0.2 remain"):
            down([row(mac="00:00:00:00:00:00", dst=REMOTE)])

    def test_session_still_established_fails(self):
        with self.assertRaisesRegex(ValueError, "expected down"):
            emulated_state.check_session({"relay": {"bgpState": "Established"}}, rib(), [], "down", "down",
                                         "relay", LOCAL, REMOTE, "cloud", STRETCHES, WORKLOAD_GATEWAY_IPS)


MAC, IP = "02:00:00:00:00:aa", "10.42.1.50"
LEARNED = {"paths": [{"valid": True, "nexthops": [{"ip": REMOTE}]}]}
FLOOD = row(mac="00:00:00:00:00:00", dst=REMOTE)


def host_rib(*prefixes):
    routes = {f"[3]:[0]:[32]:[{REMOTE}]": LEARNED, **{prefix: LEARNED for prefix in prefixes}}
    return {f"{REMOTE}:{VNI}": routes}


BINDING = f"[2]:[0]:[48]:[{MAC}]:[32]:[{IP}]"
HOST_FDB = [FLOOD,
            row(mac=MAC, dst=REMOTE, flags=["self", "extern_learn"]),
            {"ifname": f"vxlan{VNI}", "mac": MAC, "master": f"br-vni{VNI}", "flags": ["master", "extern_learn"]}]
HOST_NEIGHBOR = [{"dst": IP, "lladdr": MAC, "dev": f"br-vni{VNI}", "extern_learn": None}]


def host(state, rib_routes, fdb, neighbors):
    emulated_state.check_host(host_rib(*rib_routes), fdb, neighbors, state, REMOTE, VNI, MAC, IP)


class HostTest(unittest.TestCase):
    def test_removed_path_cannot_prove_relearning(self):
        path = {"valid": True, "removed": True, "nexthops": [{"ip": REMOTE}]}
        self.assertFalse(emulated_state.learned({"paths": [path]}, REMOTE))

    def test_present_with_route_fdb_and_neighbor_passes(self):
        host("present", [BINDING], HOST_FDB, HOST_NEIGHBOR)

    def test_absent_with_only_the_flood_entry_passes(self):
        host("absent", [], [FLOOD], [])

    def test_absent_fails_while_the_route_remains(self):
        with self.assertRaisesRegex(ValueError, "still has routes"):
            host("absent", [BINDING], [FLOOD], [])

    def test_absent_fails_while_a_kernel_neighbor_remains(self):
        dynamic = {"dst": IP, "lladdr": MAC, "dev": f"br-vni{VNI}", "state": ["STALE"]}
        for neighbor in (HOST_NEIGHBOR[0], dynamic):
            with self.subTest(neighbor=neighbor), self.assertRaisesRegex(ValueError, "kernel neighbors"):
                host("absent", [], [FLOOD], [neighbor])

    def test_a_neighbor_on_another_svi_is_ignored(self):
        neighbors = [dict(HOST_NEIGHBOR[0], dev="br-vni9999")]
        host("absent", [], [FLOOD], neighbors)
        with self.assertRaisesRegex(ValueError, "missing kernel neighbor"):
            host("present", [BINDING], HOST_FDB, neighbors)

    def test_absent_ignores_a_failed_neighbor_without_a_mac(self):
        host("absent", [], [FLOOD], [{"dst": IP, "dev": f"br-vni{VNI}", "state": ["FAILED"]}])

    def test_absent_fails_without_the_flood_entry(self):
        with self.assertRaisesRegex(ValueError, "missing IMET or vxlan10100 flood entry"):
            host("absent", [], [], [])

    def test_present_fails_without_the_route(self):
        with self.assertRaisesRegex(ValueError, "missing Type-2"):
            host("present", [], HOST_FDB, HOST_NEIGHBOR)

    def test_present_fails_without_the_bridge_entry(self):
        with self.assertRaisesRegex(ValueError, "missing bridge or VXLAN entry"):
            host("present", [BINDING], HOST_FDB[:2], HOST_NEIGHBOR)

    def test_present_fails_without_the_kernel_neighbor(self):
        with self.assertRaisesRegex(ValueError, "missing kernel neighbor"):
            host("present", [BINDING], HOST_FDB, [])

    def test_an_unknown_state_fails(self):
        with self.assertRaisesRegex(ValueError, "unknown host state"):
            host("gone", [], [FLOOD], [])

    def test_the_host_mode_reads_neighbors_in_every_state(self):
        answers = {"podman": host_rib(), "bridge": [FLOOD], "ip": []}
        argv = [str(HELPER), "host", "absent", REMOTE, str(VNI), MAC, IP]
        with mock.patch.object(subprocess, "check_output",
                               side_effect=lambda command, **_: json.dumps(answers[command[0]])) as run, \
                mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(HELPER), run_name="__main__")
        run.assert_any_call(("ip", "-j", "neigh", "show", "nud", "all"), timeout=30)


def mac_row(**fields):
    return {MAC: {"type": "remote", "remoteVtep": REMOTE, "remoteSequence": 2, "detectionCount": 0,
                  "isDuplicate": False, **fields}}


def arp_row(**fields):
    return {"ip": IP, "mac": MAC, "type": "remote", "state": "active", "remoteVtep": REMOTE, "remoteSequence": 2, **fields}


def move(number, mac_fields=None, arp_fields=None, previous=1, elapsed=30):
    answers = {f"show evpn mac vni {VNI} mac {MAC} json": mac_row(**(mac_fields or {})),
               f"show evpn arp-cache vni {VNI} ip {IP} json": arp_row(**(arp_fields or {}))}
    out = io.StringIO()
    with mock.patch.object(emulated_state, "vtysh", side_effect=answers.__getitem__), contextlib.redirect_stdout(out):
        emulated_state.check_move(number, VNI, MAC, IP, REMOTE, previous, elapsed)
    return out.getvalue().strip()


class MoveTest(unittest.TestCase):
    def test_a_new_owner_with_a_higher_sequence_prints_the_sequence(self):
        self.assertEqual(move(1), "2")

    def test_the_wrong_owner_fails(self):
        with self.assertRaisesRegex(ValueError, "expected .* via 10.0.0.2 with sequence > 1"):
            move(1, {"remoteVtep": LOCAL})

    def test_a_sequence_that_did_not_increase_fails(self):
        with self.assertRaisesRegex(ValueError, "sequence > 2"):
            move(2, {"detectionCount": 2}, previous=2)

    def test_a_neighbor_that_is_not_active_fails(self):
        with self.assertRaisesRegex(ValueError, "installed via 10.0.0.2"):
            move(1, arp_fields={"state": "stale"})

    def test_a_neighbor_at_another_sequence_fails(self):
        with self.assertRaisesRegex(ValueError, "installed via 10.0.0.2 at sequence 2"):
            move(1, arp_fields={"remoteSequence": 1})

    def test_the_count_on_an_even_move_must_equal_the_move(self):
        self.assertEqual(move(2, {"detectionCount": 2}), "2")
        with self.assertRaisesRegex(ValueError, "pre-threshold DAD state"):
            move(2, {"detectionCount": 1})

    def test_an_early_duplicate_flag_fails(self):
        with self.assertRaisesRegex(ValueError, "pre-threshold DAD state"):
            move(4, {"detectionCount": 4, "isDuplicate": True})

    def test_a_slow_lab_is_named_when_the_window_passed(self):
        with self.assertRaisesRegex(ValueError, "fixture may have aged out: 181 s"):
            move(2, {"detectionCount": 1}, elapsed=181)


def duplicate(rows):
    out = io.StringIO()
    with mock.patch.object(emulated_state, "vtysh", return_value=rows), contextlib.redirect_stdout(out):
        emulated_state.check_duplicate(VNI, MAC, 60)
    return out.getvalue().strip()


class DuplicateTest(unittest.TestCase):
    def test_a_local_mac_flagged_on_the_fifth_move_prints_the_mac(self):
        self.assertEqual(duplicate({"macs": {MAC: {"type": "local", "detectionCount": 5, "isDuplicate": True}}}), MAC)

    def test_a_missing_duplicate_flag_fails(self):
        with self.assertRaisesRegex(ValueError, "flagged locally on fifth move"):
            duplicate({"macs": {MAC: {"type": "local", "detectionCount": 5, "isDuplicate": False}}})

    def test_a_mac_missing_from_the_duplicate_list_fails(self):
        with self.assertRaisesRegex(ValueError, "flagged locally on fifth move"):
            duplicate({})

    def test_a_flag_at_another_count_or_type_fails(self):
        for fields in ({"type": "local", "detectionCount": 4}, {"type": "remote", "detectionCount": 5}):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "flagged locally"):
                duplicate({"macs": {MAC: {"isDuplicate": True, **fields}}})


class DadSettingsTest(unittest.TestCase):
    DEFAULT = {"isDuplicateAddrDetection": True, "maxMoves": 5, "detectionTime": 180,
               "isDetectionFreeze": False, "detectionFreezeTime": 0}

    def check(self, **changes):
        with mock.patch.object(emulated_state, "vtysh", return_value={**self.DEFAULT, **changes}):
            emulated_state.check_dad_settings()

    def test_only_frrs_default_without_freeze_passes(self):
        self.check()
        for changes in ({"maxMoves": 3}, {"detectionTime": 30}, {"isDuplicateAddrDetection": False},
                        {"isDetectionFreeze": True}, {"detectionFreezeTime": 30}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, f"not FRR's default.*{list(changes)[0]}"):
                self.check(**changes)


class ClearDuplicateTest(unittest.TestCase):
    def clear(self, flags):
        out = io.StringIO()
        with mock.patch.object(emulated_state, "vtysh", side_effect=[{MAC: {"isDuplicate": flag}} for flag in flags]), \
                mock.patch.object(emulated_state.subprocess, "run") as run, contextlib.redirect_stdout(out):
            emulated_state.clear_duplicate(VNI, MAC)
        return out.getvalue().strip(), run

    def test_a_clean_mac_is_left_alone(self):
        printed, run = self.clear([False, False])
        self.assertEqual(printed, f"clean {MAC}")
        run.assert_not_called()

    def test_a_duplicate_is_cleared_with_the_vni_and_mac(self):
        printed, run = self.clear([True, False])
        self.assertEqual(printed, f"cleared {MAC}")
        self.assertEqual(run.call_args.args[0][-1], f"clear evpn dup-addr vni {VNI} mac {MAC}")

    def test_a_duplicate_that_stays_fails(self):
        with self.assertRaisesRegex(ValueError, "still duplicate"):
            self.clear([True, True])


if __name__ == "__main__":
    unittest.main()
