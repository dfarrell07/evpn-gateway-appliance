"""Exercise the emulated fault probes with FRR and bridge JSON, without a lab."""

import json
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parent
PROBE = runpy.run_path(str(HERE.parent / "ansible/roles/evpn_tests/files/emulated_state.py"))
PEER = "10.44.44.2"
LOCAL = "10.44.44.1"
REMOTE = "10.200.0.1"
STRETCH = {"vlan": 100, "cloud_gateway": "10.42.1.2"}


class SessionTest(unittest.TestCase):
    def setUp(self):
        fixture = json.loads((HERE / "fixtures/emulated/session.json").read_text())
        self.neighbor = fixture["neighbor"]
        self.rib = fixture["rib"]

    def check(self, state, stretches=(STRETCH,), route_state=None):
        PROBE["check_session"](self.neighbor, self.rib, state, route_state or state,
                               PEER, LOCAL, REMOTE, "cloud_gateway", stretches)

    def test_witnesses_down_and_return_for_the_same_peer(self):
        self.check("up")
        with self.assertRaises(ValueError):
            self.check("down")
        self.neighbor[PEER]["bgpState"] = "Active"
        with self.assertRaises(ValueError):
            self.check("down")  # peer down but routes retained
        routes = self.rib.pop(f"{REMOTE}:10100")
        self.check("down")
        self.neighbor[PEER]["bgpState"] = "Established"
        with self.assertRaises(ValueError):
            self.check("up")
        self.rib[f"{REMOTE}:10100"] = routes
        self.check("up")

    def test_surviving_peer_stays_up_and_sees_the_withdrawals(self):
        with self.assertRaises(ValueError):
            self.check("up", route_state="down")
        self.rib.pop(f"{REMOTE}:10100")
        self.check("up", route_state="down")
        self.neighbor[PEER]["bgpState"] = "Active"
        with self.assertRaises(ValueError):
            self.check("up", route_state="down")

    def test_requires_the_named_peer_and_both_negotiated_families(self):
        self.neighbor["10.44.44.3"] = self.neighbor.pop(PEER)
        with self.assertRaises(KeyError):
            self.check("down")
        self.neighbor[PEER] = self.neighbor.pop("10.44.44.3")
        families = self.neighbor[PEER]["neighborCapabilities"]["multiprotocolExtensions"]
        for family in families:
            with self.subTest(family=family):
                old = families[family]
                families[family] = {"advertised": True}
                with self.assertRaises(ValueError):
                    self.check("up")
                families[family] = old

    def test_requires_fresh_routes_for_each_vni(self):
        with self.assertRaises(ValueError):
            self.check("up", [STRETCH, dict(STRETCH, vlan=200)])
        route = self.rib[f"{REMOTE}:10100"][f"[3]:[0]:[32]:[{REMOTE}]"]
        route["paths"][0]["stale"] = True
        with self.assertRaises(ValueError):
            self.check("up")
        self.neighbor[PEER]["bgpState"] = "Active"
        self.rib.clear()
        with self.assertRaises(ValueError):
            self.check("down")


class HostTest(unittest.TestCase):
    mac = "02:00:00:00:01:10"
    ip = "10.42.1.10"

    def setUp(self):
        fixture = json.loads((HERE / "fixtures/emulated/host.json").read_text())
        self.rib = fixture["rib"]
        self.fdb = fixture["fdb"]
        self.routes = self.rib[f"{LOCAL}:10100"]

    def check(self, state):
        PROBE["check_host"](self.rib, self.fdb, state, LOCAL, 10100, self.mac, self.ip)

    def test_positive_control_withdrawal_and_restore(self):
        self.check("present")
        with self.assertRaises(ValueError):
            self.check("absent")
        host_routes = {key: self.routes.pop(key) for key in list(self.routes) if key.startswith("[2]")}
        for key, route in host_routes.items():
            with self.subTest(prefix=key):
                self.routes[key] = route
                with self.assertRaises(ValueError):
                    PROBE["check_host"](self.rib, self.fdb[-1:], "absent", LOCAL, 10100, self.mac, self.ip)
                del self.routes[key]
        for row in self.fdb[:2]:
            with self.assertRaises(ValueError):
                PROBE["check_host"](self.rib, [row, self.fdb[-1]], "absent", LOCAL, 10100, self.mac, self.ip)
        host_fdb = self.fdb[:2]
        self.fdb = self.fdb[2:]
        self.check("absent")
        self.fdb[0]["dst"] = REMOTE
        with self.assertRaises(ValueError):
            self.check("absent")
        self.fdb[0]["dst"] = LOCAL
        self.fdb.extend(host_fdb)
        self.routes.update(host_routes)
        self.check("present")

    def test_rejects_wrong_binding_vtep_and_bridge(self):
        self.ip = "10.42.1.11"
        with self.assertRaises(ValueError):
            self.check("present")
        self.ip = "10.42.1.10"
        self.fdb[1]["dst"] = REMOTE
        with self.assertRaises(ValueError):
            self.check("present")
        self.fdb[1]["dst"] = LOCAL
        self.fdb[0]["master"] = "br-vni10200"
        with self.assertRaises(ValueError):
            self.check("present")

    def test_rejects_dataplane_learning_and_wrong_vlan(self):
        for row in self.fdb[:2]:
            row["flags"].remove("extern_learn")
            with self.assertRaises(ValueError):
                self.check("present")
            row["flags"].append("extern_learn")
        self.fdb[0]["vlan"] = 1
        with self.assertRaises(ValueError):
            self.check("present")
