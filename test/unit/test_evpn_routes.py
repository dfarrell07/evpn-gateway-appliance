"""Check the EVPN route checker against saved vtysh JSON, as an on-prem appliance sees two managed VTEPs."""

import copy
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

HELPER = Path(__file__).resolve().parents[2] / "test/ansible/playbooks/files/evpn_routes.py"
SPEC = importlib.util.spec_from_file_location("evpn_routes", HELPER)
evpn_routes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evpn_routes)

FIXTURES = Path(__file__).parent / "fixtures" / "evpn_routes"
ROUTES = json.loads((FIXTURES / "bgp_evpn_routes.json").read_text())
VNI = json.loads((FIXTURES / "evpn_vni_10100.json").read_text())

ONPREM, CLOUD, RELAY_ASN = "10.44.44.1", "10.100.0.2", "65100"
ONPREM_PATH = ROUTES[f"{ONPREM}:10100"]
CLOUD_ROUTES = ROUTES[f"{CLOUD}:10100"]
ORIGINS = [
    dict(vni=10100, vtep=ONPREM, asn=65044, mac="02:00:00:00:00:01", ip="10.42.1.1"),
    dict(vni=10100, vtep=CLOUD, asn=65200, mac="02:00:00:00:00:02", ip="10.42.1.2"),
]


def check(routes=ROUTES, vni=VNI, origins=ORIGINS, kind_vteps=(), local_vtep=ONPREM):
    """Run the check from the on-prem appliance (or, with local_vtep "", the relay) with vtysh answering from the given JSON."""
    def vtysh(command):
        if command == "show bgp l2vpn evpn route detail json":
            return routes
        if command == "show evpn vni 10100 json":
            return vni
        raise AssertionError(command)

    with patch.object(evpn_routes, "vtysh", vtysh):
        evpn_routes.check_routes(origins, list(kind_vteps), "65200", local_vtep, RELAY_ASN)


def mutated(change):
    routes = copy.deepcopy(ROUTES)
    change(routes[f"{CLOUD}:10100"])
    return routes


def cloud_path(routes, prefix):
    return routes[prefix]["paths"][0][0]


def relay_view(aspath_of=lambda origin_asn: origin_asn):
    """The relay peers with each VTEP directly: the AS path is the origin's ASN and the peer is the VTEP."""
    routes = copy.deepcopy(ROUTES)
    for vtep, asn in ((ONPREM, "65044"), (CLOUD, "65200")):
        for route in routes[f"{vtep}:10100"].values():
            for path in route["paths"][0]:
                path["aspath"], path["peer"] = {"string": aspath_of(asn)}, {"peerId": vtep}
    return routes


class CheckRoutes(unittest.TestCase):
    def test_expected_routes_pass_and_a_learned_host_route_is_ignored(self):
        self.assertIn("[2]:[0]:[48]:[02:00:00:00:00:99]:[32]:[10.42.1.99]", CLOUD_ROUTES)
        check()

    def test_the_relay_sees_each_vtep_as_its_direct_peer(self):
        check(relay_view(), local_vtep="")

    def test_a_relay_path_through_another_AS_fails(self):
        with self.assertRaisesRegex(ValueError, "AS path '65044'"):
            check(relay_view(lambda asn: f"65100 {asn}"), local_vtep="")

    def test_a_relay_path_from_another_peer_fails(self):
        routes = relay_view()
        cloud_path(routes[f"{CLOUD}:10100"], "[3]:[0]:[32]:[10.100.0.2]")["peer"]["peerId"] = "10.100.0.9"
        with self.assertRaisesRegex(ValueError, "expected one valid"):
            check(routes, local_vtep="")

    def test_kind_vtep_needs_its_own_type3(self):
        annotation = json.dumps({"ega-vtep": {"ips": ["10.89.0.5"]}})
        with self.assertRaisesRegex(ValueError, r"missing Type-3 \[\(10100, '10\.89\.0\.5'\)\]"):
            check(kind_vteps=[annotation])

    def test_missing_type3_fails(self):
        routes = mutated(lambda cloud: cloud.pop("[3]:[0]:[32]:[10.100.0.2]"))
        with self.assertRaisesRegex(ValueError, "missing Type-3"):
            check(routes)

    def test_missing_gateway_binding_fails(self):
        routes = mutated(lambda cloud: cloud.pop("[2]:[0]:[48]:[02:00:00:00:00:02]:[32]:[10.42.1.2]"))
        with self.assertRaisesRegex(ValueError, "missing Type-2"):
            check(routes)

    def test_wrong_route_target_fails(self):
        def change(cloud):
            cloud_path(cloud, "[3]:[0]:[32]:[10.100.0.2]")["extendedCommunity"]["string"] = "RT:65200:10200 ET:8"
        with self.assertRaisesRegex(ValueError, "RT:65200:10200"):
            check(mutated(change))

    def test_path_not_through_the_relay_fails(self):
        def change(cloud):
            cloud_path(cloud, "[3]:[0]:[32]:[10.100.0.2]")["aspath"]["string"] = "65200"
        with self.assertRaisesRegex(ValueError, "AS path '65100 65200'"):
            check(mutated(change))

    def test_wrong_next_hop_fails(self):
        def change(cloud):
            cloud_path(cloud, "[3]:[0]:[32]:[10.100.0.2]")["nexthops"] = [{"ip": "10.100.0.9"}]
        with self.assertRaisesRegex(ValueError, "next hop 10.100.0.2"):
            check(mutated(change))

    def test_removed_path_fails(self):
        def change(cloud):
            cloud_path(cloud, "[3]:[0]:[32]:[10.100.0.2]")["removed"] = True
        with self.assertRaisesRegex(ValueError, "non-stale"):
            check(mutated(change))

    def test_stale_path_fails(self):
        def change(cloud):
            cloud_path(cloud, "[3]:[0]:[32]:[10.100.0.2]")["stale"] = True
        with self.assertRaisesRegex(ValueError, "non-stale"):
            check(mutated(change))

    def test_invalid_path_fails(self):
        def change(cloud):
            cloud_path(cloud, "[2]:[0]:[48]:[02:00:00:00:00:02]:[32]:[10.42.1.2]")["valid"] = False
        with self.assertRaisesRegex(ValueError, "expected one valid"):
            check(mutated(change))

    def test_gateway_ip_bound_to_another_mac_fails(self):
        def change(cloud):
            cloud["[2]:[0]:[48]:[02:00:00:00:00:77]:[32]:[10.42.1.2]"] = copy.deepcopy(
                cloud["[2]:[0]:[48]:[02:00:00:00:00:02]:[32]:[10.42.1.2]"])
            cloud["[2]:[0]:[48]:[02:00:00:00:00:77]:[32]:[10.42.1.2]"]["mac"] = "02:00:00:00:00:77"
        with self.assertRaisesRegex(ValueError, "unexpected gateway MAC/IP"):
            check(mutated(change))

    def test_wrong_route_distinguisher_fails(self):
        routes = copy.deepcopy(ROUTES)
        routes[f"{CLOUD}:10200"] = routes.pop(f"{CLOUD}:10100")
        with self.assertRaisesRegex(ValueError, "expected 10.100.0.2:10100"):
            check(routes)

    def test_unexpected_originator_fails(self):
        routes = copy.deepcopy(ROUTES)
        # An RD outside the managed VTEPs is attributed by its Type-3 originator, which nothing declared.
        stray = copy.deepcopy(ROUTES[f"{CLOUD}:10100"]["[3]:[0]:[32]:[10.100.0.2]"])
        stray["ip"] = "10.100.0.9"
        routes["10.100.0.9:10100"] = {"[3]:[0]:[32]:[10.100.0.9]": stray}
        with self.assertRaisesRegex(ValueError, "unexpected origin"):
            check(routes)

    def test_remote_vtep_not_installed_fails(self):
        with self.assertRaisesRegex(ValueError, r"installed remote VTEPs \[\], expected \['10.100.0.2'\]"):
            check(vni=dict(VNI, remoteVteps=[]))

    def test_extra_installed_remote_vtep_fails(self):
        extra = dict(VNI, remoteVteps=VNI["remoteVteps"] + [{"ip": "10.100.0.9"}])
        with self.assertRaisesRegex(ValueError, "installed remote VTEPs"):
            check(vni=extra)

    def test_no_managed_vteps_fails(self):
        with self.assertRaisesRegex(ValueError, "no managed VTEPs"):
            check(origins=[])

    def test_duplicate_vxlan_source_fails(self):
        with self.assertRaisesRegex(ValueError, "duplicate VXLAN source"):
            check(origins=ORIGINS + [ORIGINS[0]])


class LocalOriginsTest(unittest.TestCase):
    """The stretches an inventory declares carry only onprem_gateway; the workload side reads the simulator's addresses."""

    STRETCHES = [dict(vlan=100, name="production", subnet="10.42.1.0/24", onprem_gateway="10.42.1.1")]

    @staticmethod
    def links(svi, gateway):
        return [
            dict(ifname="vxlan10100", linkinfo=dict(info_data=dict(id=10100, local="10.100.0.9"))),
            dict(ifname=svi, address="02:00:00:00:00:09", addr_info=[dict(family="inet", local=gateway)]),
        ]

    def test_the_workload_side_takes_its_gateway_from_the_simulator_addresses(self):
        with patch.object(evpn_routes, "read_json", return_value=self.links("br-vni10100", "10.42.1.2")):
            origins = evpn_routes.local_origins(
                self.STRETCHES, "cloud", "10.100.0.9", "65200", json.dumps({"production": "10.42.1.2"}))
        self.assertEqual(origins[0]["ip"], "10.42.1.2")

    def test_the_onprem_side_takes_the_stretchs_onprem_gateway(self):
        with patch.object(evpn_routes, "read_json", return_value=self.links("trunk.100", "10.42.1.1")):
            origins = evpn_routes.local_origins(self.STRETCHES, "onprem", "10.100.0.9", "65044")
        self.assertEqual(origins[0]["ip"], "10.42.1.1")


if __name__ == "__main__":
    unittest.main()
