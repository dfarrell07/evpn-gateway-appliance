"""Check the kernel FDB reader against saved iproute2 JSON for both VXLAN layouts."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

HELPER = Path(__file__).resolve().parents[2] / "test/ansible/playbooks/files/kernel_fdb.py"
SPEC = importlib.util.spec_from_file_location("kernel_fdb", HELPER)
kernel_fdb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kernel_fdb)

MAC, PROBE = "02:00:00:00:00:02", "10.42.1.2"
GROUP = [{"id": 11, "group": [{"id": 21}, {"id": 22}], "fdb": None},
         {"id": 21, "gateway": "10.44.44.1", "fdb": None},
         {"id": 22, "gateway": "10.44.44.2", "fdb": None}]
BRIDGE_ROW = {"mac": MAC, "master": "br-vni10100", "flags": ["extern_learn"], "state": ""}
NEIGH = [{"dst": PROBE, "lladdr": MAC}]


def entry(**fields):
    return dict({"mac": MAC, "flags": ["extern_learn", "self"], "state": ""}, **fields)


def read(fdb, *, tunnels=(), hops=GROUP, neigh=NEIGH):
    def read_json(*command):
        if command[:4] == ("bridge", "-j", "vlan", "tunnelshow"):
            return list(tunnels)
        if command[:4] == ("bridge", "-j", "fdb", "show"):
            return fdb
        if command[:3] == ("ip", "-j", "neigh"):
            return neigh
        if command[:5] == ("ip", "-j", "nexthop", "show", "fdb"):
            return hops
        raise AssertionError(command)

    return read_json


def hops_of(fdb, *args, **kwargs):
    with patch.object(kernel_fdb, "read_json", read(fdb, **kwargs)), patch.object(kernel_fdb, "run") as run:
        result = kernel_fdb.next_hops(MAC, 10100, *args)
    return result, run


class PerVniDevice(unittest.TestCase):
    def test_next_hop_group_lists_every_member(self):
        result, _ = hops_of([BRIDGE_ROW, entry(nhid=11)])
        self.assertEqual(result, ["10.44.44.1", "10.44.44.2"])

    def test_single_next_hop_entry_lists_its_gateway(self):
        result, _ = hops_of([BRIDGE_ROW, entry(nhid=21)])
        self.assertEqual(result, ["10.44.44.1"])

    def test_destination_entry_lists_the_destination(self):
        result, _ = hops_of([BRIDGE_ROW, entry(dst="10.44.44.1")])
        self.assertEqual(result, ["10.44.44.1"])

    def test_probe_pings_from_the_bridge_and_needs_the_neighbour(self):
        result, run = hops_of([BRIDGE_ROW, entry(dst="10.44.44.1")], PROBE)
        self.assertEqual(result, ["10.44.44.1"])
        self.assertIn("br-vni10100", run.call_args.args[0])
        with self.assertRaises(SystemExit) as raised:
            hops_of([BRIDGE_ROW, entry(dst="10.44.44.1")], PROBE, neigh=[])
        self.assertIn("Expected neighbour", str(raised.exception))

    def test_no_bridge_entry_fails(self):
        with self.assertRaises(SystemExit) as raised:
            hops_of([entry(dst="10.44.44.1")])
        self.assertIn("No forwarding bridge FDB entry", str(raised.exception))

    def test_bridge_entry_of_another_bridge_fails(self):
        with self.assertRaises(SystemExit):
            hops_of([dict(BRIDGE_ROW, master="br0"), entry(dst="10.44.44.1")])

    def test_permanent_bridge_entry_fails(self):
        with self.assertRaises(SystemExit):
            hops_of([dict(BRIDGE_ROW, state="permanent"), entry(dst="10.44.44.1")])

    def test_rejected_entry_fails(self):
        with self.assertRaises(SystemExit) as raised:
            hops_of([BRIDGE_ROW])
        self.assertIn("reject FRR next-hop group entries", str(raised.exception))

    def test_two_entries_fail(self):
        with self.assertRaises(SystemExit):
            hops_of([BRIDGE_ROW, entry(dst="10.44.44.1"), entry(dst="10.44.44.2")])

    def test_data_plane_entry_fails(self):
        with self.assertRaises(SystemExit) as raised:
            hops_of([BRIDGE_ROW, entry(dst="10.44.44.1", flags=["self"])])
        self.assertIn("not installed by EVPN", str(raised.exception))

    def test_entry_with_destination_and_next_hop_fails(self):
        with self.assertRaises(SystemExit):
            hops_of([BRIDGE_ROW, entry(dst="10.44.44.1", nhid=11)])

    def test_missing_next_hop_fails(self):
        with self.assertRaises(SystemExit) as raised:
            hops_of([BRIDGE_ROW, entry(nhid=99)])
        self.assertIn("not installed", str(raised.exception))


class SharedVxlanDevice(unittest.TestCase):
    TUNNELS = [{"ifname": "vxlan0", "tunnels": [{"vlan": 2, "tunid": 10100, "tunidEnd": 10300}]}]
    ROW = {"mac": MAC, "master": "br0", "vlan": 2, "flags": ["extern_learn"], "state": ""}

    def test_device_and_vlan_come_from_the_tunnel_mapping(self):
        result, run = hops_of([self.ROW, entry(src_vni=10100, nhid=11)], tunnels=self.TUNNELS)
        self.assertEqual(result, ["10.44.44.1", "10.44.44.2"])
        run.assert_not_called()

    def test_kind_requires_externally_learned_bridge_entries(self):
        with self.assertRaises(SystemExit):
            hops_of([dict(self.ROW, flags=[]), entry(src_vni=10100, nhid=11)], "--shared", tunnels=self.TUNNELS)
        result, _ = hops_of([self.ROW, entry(src_vni=10100, dst="10.44.44.1")], "--shared", tunnels=self.TUNNELS)
        self.assertEqual(result, ["10.44.44.1"])
        with self.assertRaises(SystemExit):
            hops_of([BRIDGE_ROW, entry(dst="10.44.44.1")], "--shared")

    def test_shared_entry_must_identify_its_vni(self):
        with self.assertRaises(SystemExit):
            hops_of([self.ROW, entry(nhid=11)], tunnels=self.TUNNELS)

    def test_entry_of_another_vni_does_not_count(self):
        with self.assertRaises(SystemExit):
            hops_of([self.ROW, entry(src_vni=10200, nhid=11)], tunnels=self.TUNNELS)

    def test_bridge_entry_on_another_vlan_fails(self):
        with self.assertRaises(SystemExit):
            hops_of([dict(self.ROW, vlan=3), entry(src_vni=10100, nhid=11)], tunnels=self.TUNNELS)

    def test_vlan_is_offset_within_a_tunnel_range(self):
        fdb = [dict(self.ROW, vlan=102), entry(src_vni=10200, nhid=11)]
        with patch.object(kernel_fdb, "read_json", read(fdb, tunnels=self.TUNNELS)), patch.object(kernel_fdb, "run"):
            self.assertEqual(kernel_fdb.next_hops(MAC, 10200), ["10.44.44.1", "10.44.44.2"])


if __name__ == "__main__":
    unittest.main()
