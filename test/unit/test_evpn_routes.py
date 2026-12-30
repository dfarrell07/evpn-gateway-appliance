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
RELAY, OTHER_RELAY = "10.44.44.2", "10.44.44.6"
ONPREM_PATH = ROUTES[f"{ONPREM}:10100"]
CLOUD_ROUTES = ROUTES[f"{CLOUD}:10100"]
ORIGINS = [
    dict(vni=10100, vtep=ONPREM, asn=65044, mac="02:00:00:00:00:01", ip="10.42.1.1"),
    dict(vni=10100, vtep=CLOUD, asn=65200, mac="02:00:00:00:00:02", ip="10.42.1.2"),
]


def check(routes=ROUTES, vni=VNI, origins=ORIGINS, kind_vteps=(), local_vtep=ONPREM, relays=(RELAY,)):
    """Run the check from the on-prem appliance (or, with local_vtep "", the relay) with vtysh answering from the given JSON."""
    def vtysh(command):
        if command == "show bgp l2vpn evpn route detail json":
            return routes
        if command == "show evpn vni 10100 json":
            return vni
        raise AssertionError(command)

    with patch.object(evpn_routes, "vtysh", vtysh):
        evpn_routes.check_routes(origins, list(kind_vteps), "65200", local_vtep, RELAY_ASN, list(relays))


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
        with self.assertRaisesRegex(ValueError, "one valid, non-stale path"):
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

    def test_one_path_fails_when_two_relays_are_expected(self):
        with self.assertRaisesRegex(ValueError, "one valid, non-stale path from each of"):
            check(relays=(RELAY, OTHER_RELAY))

    @staticmethod
    def two_paths(*peers):
        """Give every cloud route one path from each of the given relay peers."""
        def change(cloud):
            for prefix, route in cloud.items():
                if prefix.startswith("["):
                    path = route["paths"][0][0]
                    route["paths"] = [[dict(path, peer={"peerId": peer})] for peer in peers]
        return mutated(change)

    def test_one_path_through_each_relay_passes(self):
        check(self.two_paths(RELAY, OTHER_RELAY), relays=(RELAY, OTHER_RELAY))

    def test_two_paths_from_one_relay_fail(self):
        # The other relay's path is lost; a second path from the same peer must not cover it.
        with self.assertRaisesRegex(ValueError, "one valid, non-stale path from each of"):
            check(self.two_paths(RELAY, RELAY), relays=(RELAY, OTHER_RELAY))

    def test_two_paths_from_the_only_relay_fail(self):
        with self.assertRaisesRegex(ValueError, "one valid, non-stale path from each of"):
            check(self.two_paths(RELAY, RELAY))

    def test_path_from_an_unexpected_peer_fails(self):
        with self.assertRaisesRegex(ValueError, "one valid, non-stale path from each of"):
            check(self.two_paths("10.44.44.9"))

    def test_path_without_a_peer_fails(self):
        routes = mutated(lambda cloud: cloud_path(cloud, "[3]:[0]:[32]:[10.100.0.2]").pop("peer"))
        with self.assertRaisesRegex(ValueError, "one valid, non-stale path from each of"):
            check(routes)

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
            dict(ifname="vxlan10100", linkinfo=dict(
                info_kind="vxlan", info_slave_kind="bridge",
                info_data=dict(id=10100, local="10.100.0.9", learning=False), info_slave_data=dict(learning=False))),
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


EDGE_ROUTE = json.loads((FIXTURES / "edge_mac_route.json").read_text())
LINKS = json.loads((FIXTURES / "vxlan_links.json").read_text())
GATEWAY = json.loads((FIXTURES / "gateway_mac.json").read_text())
FDB = json.loads((FIXTURES / "vxlan_fdb.json").read_text())
EDGE = ("10.44.44.1", "02:00:5e:00:10:10", "03:02:65:67:61:00:01:00:00:01", "65044")
GATEWAY_MAC = "02:00:5e:00:00:01"


def edge_path(route):
    return route["paths"][0][0]


class VxlanWithoutLearning(unittest.TestCase):
    def links(self):
        return {link["ifname"]: link for link in copy.deepcopy(LINKS)}

    def test_learning_off_returns_the_vxlan_settings(self):
        self.assertEqual(evpn_routes.vxlan_without_learning(self.links(), 10100)["id"], 10100)

    def test_learning_on_the_vxlan_device_fails(self):
        links = self.links()
        links["vxlan10100"]["linkinfo"]["info_data"]["learning"] = True
        with self.assertRaisesRegex(ValueError, "learning off on VXLAN and bridge port"):
            evpn_routes.vxlan_without_learning(links, 10100)

    def test_learning_on_the_bridge_port_fails(self):
        links = self.links()
        links["vxlan10100"]["linkinfo"]["info_slave_data"]["learning"] = True
        with self.assertRaisesRegex(ValueError, "learning off on VXLAN and bridge port"):
            evpn_routes.vxlan_without_learning(links, 10100)

    def test_unreported_learning_fails(self):
        links = self.links()
        del links["vxlan10100"]["linkinfo"]["info_data"]["learning"]
        with self.assertRaisesRegex(ValueError, "learning off"):
            evpn_routes.vxlan_without_learning(links, 10100)

    def test_device_that_is_not_a_bridge_port_fails(self):
        links = self.links()
        del links["vxlan10100"]["linkinfo"]["info_slave_kind"]
        with self.assertRaisesRegex(ValueError, "learning off"):
            evpn_routes.vxlan_without_learning(links, 10100)

    def test_missing_device_fails(self):
        with self.assertRaisesRegex(ValueError, "vxlan10300: expected learning off"):
            evpn_routes.vxlan_without_learning(self.links(), 10300)


class CheckEdge(unittest.TestCase):
    def run_check(self, route, *, args=EDGE, from_json=True):
        if from_json:
            return evpn_routes.check_edge(*args, json.dumps(route))
        commands = []

        def vtysh(command):
            commands.append(command)
            return route

        with patch.object(evpn_routes, "vtysh", vtysh):
            evpn_routes.check_edge(*args)
        return commands

    def mutated(self, change):
        route = copy.deepcopy(EDGE_ROUTE)
        change(edge_path(route))
        return route

    def test_expected_route_passes(self):
        self.run_check(EDGE_ROUTE)

    def test_route_is_read_from_the_local_speaker_by_default(self):
        self.assertEqual(self.run_check(EDGE_ROUTE, from_json=False),
                         ["show bgp l2vpn evpn route rd 10.44.44.1:10100 mac 02:00:5e:00:10:10 json"])

    def test_wrong_segment_fails(self):
        with self.assertRaisesRegex(ValueError, "on ES 03:02:65:67:61:00:01:00:00:01"):
            self.run_check(self.mutated(lambda path: path.update(esi="03:02:65:67:61:00:01:00:00:02")))

    def test_missing_segment_fails(self):
        with self.assertRaisesRegex(ValueError, "expected Type-2"):
            self.run_check(self.mutated(lambda path: path.pop("esi")))

    def test_wrong_vni_fails(self):
        with self.assertRaisesRegex(ValueError, "VNI 10100"):
            self.run_check(self.mutated(lambda path: path.update(vni=10200)))

    def test_wrong_route_target_fails(self):
        with self.assertRaisesRegex(ValueError, "RT:65044:10100"):
            self.run_check(self.mutated(lambda path: path["extendedCommunity"].update(string="RT:65200:10100 ET:8")))

    def test_extra_route_target_fails(self):
        with self.assertRaisesRegex(ValueError, "RT:65044:10100"):
            self.run_check(self.mutated(lambda path: path["extendedCommunity"].update(
                string="RT:65044:10100 RT:65044:10200 ET:8")))

    def test_next_hop_of_another_appliance_fails(self):
        with self.assertRaisesRegex(ValueError, "via 10.44.44.1"):
            self.run_check(self.mutated(lambda path: path.update(nexthops=[{"ip": "10.44.44.2"}])))

    def test_two_next_hops_fail(self):
        with self.assertRaisesRegex(ValueError, "via 10.44.44.1"):
            self.run_check(self.mutated(lambda path: path.update(nexthops=[{"ip": "10.44.44.1"}, {"ip": "10.44.44.2"}])))

    def test_stale_path_fails(self):
        with self.assertRaisesRegex(ValueError, "expected Type-2"):
            self.run_check(self.mutated(lambda path: path.update(stale=True)))

    def test_invalid_path_fails(self):
        with self.assertRaisesRegex(ValueError, "expected Type-2"):
            self.run_check(self.mutated(lambda path: path.update(valid=False)))

    def test_removed_edge_path_fails(self):
        with self.assertRaisesRegex(ValueError, "expected Type-2"):
            self.run_check(self.mutated(lambda path: path.update(removed=True)))

    def test_route_of_another_mac_fails(self):
        route = dict(EDGE_ROUTE, mac="02:00:5e:00:10:11")
        with self.assertRaisesRegex(ValueError, "expected Type-2 for 02:00:5e:00:10:10"):
            self.run_check(route)

    def test_route_of_another_distinguisher_fails(self):
        route = dict(EDGE_ROUTE, rd="10.44.44.2:10100")
        with self.assertRaisesRegex(ValueError, "expected Type-2"):
            self.run_check(route)

    def test_no_route_fails(self):
        with self.assertRaisesRegex(ValueError, "expected Type-2"):
            self.run_check({})

    def test_one_good_path_among_bad_ones_passes(self):
        route = copy.deepcopy(EDGE_ROUTE)
        route["paths"] = [[dict(edge_path(route), valid=False)], [edge_path(route)]]
        self.run_check(route)


ES_ROUTES = json.loads((FIXTURES / "es_neighbor_routes.json").read_text())
PEER_VTEP, ESI, SURVIVOR = "10.44.44.5", "03:02:65:67:61:00:01:00:00:01", "10.44.44.14"
PER_VNI = f"[1]:[0]:[{ESI}]:[32]:[0.0.0.0]:[0]"
PER_SEGMENT = f"[1]:[4294967295]:[{ESI}]:[32]:[0.0.0.0]:[0]"
SEGMENT = f"[4]:[{ESI}]:[32]:[10.44.44.5]"


class CheckEsRoutes(unittest.TestCase):
    def run_check(self, routes=ES_ROUTES, vlans=("100", "200", "300"), *, from_json=True):
        if from_json:
            return evpn_routes.check_es_routes(PEER_VTEP, ESI, SURVIVOR, list(vlans), json.dumps(routes))
        commands = []

        def vtysh(command):
            commands.append(command)
            return routes

        with patch.object(evpn_routes, "vtysh", vtysh):
            evpn_routes.check_es_routes(PEER_VTEP, ESI, SURVIVOR, list(vlans))
        return commands

    def routes(self, change):
        routes = copy.deepcopy(ES_ROUTES)
        change(routes)
        return routes

    def test_expected_routes_pass(self):
        self.run_check()

    def test_routes_are_read_from_the_relay_neighbor(self):
        self.assertEqual(self.run_check(from_json=False), [f"show bgp l2vpn evpn neighbors {SURVIVOR} routes json"])

    def test_nested_path_groups_pass(self):
        def change(routes):
            for rd in ("10.44.44.5:1", "10.44.44.5:10100", "10.44.44.5:10200", "10.44.44.5:10300"):
                for route in routes[rd].values():
                    if isinstance(route, dict):
                        route["paths"] = [route["paths"]]
        self.run_check(self.routes(change))

    def test_missing_stretch_covered_by_extra_paths_fails(self):
        # The old count-based check accepted this: the lost stretch's route was made up by a second path
        # for a surviving one.
        def change(routes):
            del routes["10.44.44.5:10300"]
            route = routes["10.44.44.5:10100"][PER_VNI]
            route["paths"].append(dict(route["paths"][0], bestpath=False))
        with self.assertRaisesRegex(ValueError, r"per-VNI Ethernet A-D .*10\.44\.44\.5:10300"):
            self.run_check(self.routes(change))

    def test_stale_per_vni_route_fails(self):
        def change(routes):
            routes["10.44.44.5:10200"][PER_VNI]["paths"][0]["stale"] = True
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(self.routes(change))

    def test_invalid_per_vni_route_fails(self):
        def change(routes):
            routes["10.44.44.5:10200"][PER_VNI]["paths"][0]["valid"] = False
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(self.routes(change))

    def test_removed_per_vni_route_fails(self):
        def change(routes):
            routes["10.44.44.5:10200"][PER_VNI]["paths"][0]["removed"] = True
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(self.routes(change))

    def test_per_vni_route_of_another_segment_fails(self):
        def change(routes):
            other = PER_VNI.replace(ESI, "03:02:65:67:61:00:01:00:00:02")
            routes["10.44.44.5:10200"][other] = routes["10.44.44.5:10200"].pop(PER_VNI)
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(self.routes(change))

    def test_route_for_an_unconfigured_stretch_fails(self):
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(vlans=("100", "200"))

    def test_no_stretches_fails(self):
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(vlans=())

    def test_missing_per_segment_route_fails(self):
        with self.assertRaisesRegex(ValueError, r"per-segment Ethernet A-D in \[\]"):
            self.run_check(self.routes(lambda routes: routes["10.44.44.5:1"].pop(PER_SEGMENT)))

    def test_stale_per_segment_route_fails(self):
        def change(routes):
            routes["10.44.44.5:1"][PER_SEGMENT]["paths"][0]["stale"] = True
        with self.assertRaisesRegex(ValueError, r"per-segment Ethernet A-D in \[\]"):
            self.run_check(self.routes(change))

    def test_wrong_segment_originator_fails(self):
        def change(routes):
            rd = routes["10.44.44.5:1"]
            rd[SEGMENT.replace(PEER_VTEP, "10.44.44.99")] = rd.pop(SEGMENT)
        with self.assertRaisesRegex(ValueError, "Type-4"):
            self.run_check(self.routes(change))

    def test_missing_segment_route_fails(self):
        with self.assertRaisesRegex(ValueError, r"Type-4 in \[\]"):
            self.run_check(self.routes(lambda routes: routes["10.44.44.5:1"].pop(SEGMENT)))

    def test_routes_of_another_appliance_do_not_count(self):
        def change(routes):
            routes["10.44.44.1:10300"] = routes.pop("10.44.44.5:10300")
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(self.routes(change))

    def test_same_segment_routes_of_another_appliance_are_ignored(self):
        # Both appliances advertise the shared segment; only the peer's routes count.
        def change(routes):
            for rd in ("1", "10100", "10200", "10300"):
                routes[f"10.44.44.1:{rd}"] = copy.deepcopy(routes[f"10.44.44.5:{rd}"])
        self.run_check(self.routes(change))

    def test_per_vni_route_with_a_nonzero_ethernet_tag_fails(self):
        def change(routes):
            routes["10.44.44.5:10200"][PER_VNI.replace("[1]:[0]:", "[1]:[200]:")] = (
                routes["10.44.44.5:10200"].pop(PER_VNI))
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(self.routes(change))

    def test_no_stretches_and_no_per_vni_routes_fails(self):
        def change(routes):
            for vni in ("10100", "10200", "10300"):
                routes[f"10.44.44.5:{vni}"].pop(PER_VNI)
        with self.assertRaisesRegex(ValueError, "per-VNI Ethernet A-D"):
            self.run_check(self.routes(change), vlans=())


class CheckAnycast(unittest.TestCase):
    def run_check(self, vlans=("100",), *, links=LINKS, gateway=GATEWAY, fdb=FDB):
        def read_json(*command):
            if command == ("ip", "-d", "-j", "link", "show"):
                return links
            if command[:5] == ("bridge", "-j", "fdb", "show", "brport"):
                return fdb
            raise AssertionError(command)

        def vtysh(command):
            if command.startswith("show evpn mac vni 10100 mac "):
                return gateway
            raise AssertionError(command)

        with patch.object(evpn_routes, "read_json", read_json), patch.object(evpn_routes, "vtysh", vtysh):
            evpn_routes.check_anycast(list(vlans))

    def gateway(self, **change):
        entry = dict(GATEWAY[GATEWAY_MAC], **change)
        return {GATEWAY_MAC: entry}

    def test_expected_gateway_passes(self):
        self.run_check()

    def test_no_stretches_fails(self):
        with self.assertRaisesRegex(ValueError, "no stretches"):
            self.run_check(vlans=())

    def test_every_stretch_is_checked(self):
        links = copy.deepcopy(LINKS)
        links[1]["linkinfo"]["info_slave_data"]["learning"] = True
        with self.assertRaisesRegex(ValueError, "vxlan10200: expected learning off"):
            self.run_check(vlans=("100", "200"), links=links)

    def test_learning_on_after_a_fault_fails(self):
        links = copy.deepcopy(LINKS)
        links[0]["linkinfo"]["info_slave_data"]["learning"] = True
        with self.assertRaisesRegex(ValueError, "learning off"):
            self.run_check(links=links)

    def test_gateway_learned_from_a_remote_vtep_fails(self):
        with self.assertRaisesRegex(ValueError, "a local, non-duplicate gateway"):
            self.run_check(gateway=self.gateway(type="remote"))

    def test_gateway_on_another_interface_fails(self):
        with self.assertRaisesRegex(ValueError, "on trunk.100"):
            self.run_check(gateway=self.gateway(intf="trunk.200"))

    def test_duplicate_gateway_fails(self):
        with self.assertRaisesRegex(ValueError, "non-duplicate"):
            self.run_check(gateway=self.gateway(isDuplicate=True))

    def test_missing_duplicate_flag_fails(self):
        gateway = self.gateway()
        del gateway[GATEWAY_MAC]["isDuplicate"]
        with self.assertRaisesRegex(ValueError, "non-duplicate"):
            self.run_check(gateway=gateway)

    def test_absent_gateway_fails(self):
        with self.assertRaisesRegex(ValueError, "non-duplicate"):
            self.run_check(gateway={})

    def test_mac_move_fails(self):
        with self.assertRaisesRegex(ValueError, "localSequence 0"):
            self.run_check(gateway=self.gateway(localSequence=1))
        with self.assertRaisesRegex(ValueError, "remoteSequence 0"):
            self.run_check(gateway=self.gateway(remoteSequence=3))

    def test_boolean_sequence_fails(self):
        with self.assertRaisesRegex(ValueError, "localSequence 0"):
            self.run_check(gateway=self.gateway(localSequence=False))

    def test_gateway_mac_in_the_kernel_fdb_fails(self):
        fdb = FDB + [{"mac": GATEWAY_MAC, "dst": "10.100.0.2", "flags": ["self"]}]
        with self.assertRaisesRegex(ValueError, "none for 02:00:5e:00:00:01"):
            self.run_check(fdb=fdb)

    def test_only_flood_entries_in_the_kernel_fdb_fail(self):
        with self.assertRaisesRegex(ValueError, "a remote MAC in the kernel FDB"):
            self.run_check(fdb=FDB[:1])

    def test_flood_and_permanent_entries_alone_in_the_kernel_fdb_fail(self):
        with self.assertRaisesRegex(ValueError, "a remote MAC in the kernel FDB"):
            self.run_check(fdb=FDB[:2])

    def test_a_learned_row_without_a_vtep_is_not_a_remote_mac(self):
        with self.assertRaisesRegex(ValueError, "a remote MAC in the kernel FDB"):
            self.run_check(fdb=FDB[:2] + [{"mac": "02:00:00:00:00:02", "master": "br-vni10100", "flags": ["extern_learn"]}])

    def test_a_row_with_a_vtep_that_frr_did_not_install_is_not_a_remote_mac(self):
        with self.assertRaisesRegex(ValueError, "a remote MAC in the kernel FDB"):
            self.run_check(fdb=FDB[:2] + [{"mac": "02:00:00:00:00:02", "dst": "10.100.0.2", "flags": ["self"]}])

    def test_empty_kernel_fdb_fails(self):
        with self.assertRaisesRegex(ValueError, "a remote MAC in the kernel FDB"):
            self.run_check(fdb=[])

    def test_fdb_row_without_a_mac_fails(self):
        with self.assertRaisesRegex(ValueError, "a remote MAC in the kernel FDB"):
            self.run_check(fdb=FDB + [{"flags": ["self"]}])


if __name__ == "__main__":
    unittest.main()
