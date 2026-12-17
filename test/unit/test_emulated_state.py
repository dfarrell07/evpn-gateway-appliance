"""Check the emulated-fabric state probe on canned `show bgp l2vpn evpn` and `bridge fdb` data."""

import importlib.util
from pathlib import Path
import unittest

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
HOST_NEIGHBOR = [{"dst": IP, "lladdr": MAC, "extern_learn": None}]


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

    def test_absent_fails_while_the_kernel_neighbor_remains(self):
        with self.assertRaisesRegex(ValueError, "kernel neighbors"):
            host("absent", [], [FLOOD], HOST_NEIGHBOR)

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


if __name__ == "__main__":
    unittest.main()
