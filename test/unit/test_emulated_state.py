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


if __name__ == "__main__":
    unittest.main()
