"""Render the NetworkManager dispatchers and check which bridge settings they change."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from jinja2 import Environment

TEMPLATES = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance/templates"
STUB = """#!/bin/sh
echo "$*" >> "$D/calls"
[ "$1 $2" != "vlan show" ] || cat "$D/vlans"
"""


def run(template, iface, action, vlans=""):
    """Dispatch one event with evpn_stretches on VLANs 100 and 200; return the bridge changes."""
    script = Environment(trim_blocks=True).from_string((TEMPLATES / template).read_text()).render(
        evpn_stretches=[{"vlan": 100}, {"vlan": 200}])
    with tempfile.TemporaryDirectory() as d:
        Path(d, "bridge").write_text(STUB)
        Path(d, "bridge").chmod(0o755)
        Path(d, "vlans").write_text(vlans)
        Path(d, "calls").touch()
        subprocess.run(["bash", "-c", script, "dispatcher", iface, action], check=True,
                       env=dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d))
        return [call for call in Path(d, "calls").read_text().splitlines() if not call.startswith("vlan show")]


class NmDispatch(unittest.TestCase):
    def test_neigh_suppress_changes_only_an_appliance_vxlan_coming_up(self):
        for iface, action, changed in (("vxlan10100", "up", True), ("vxlan10200", "up", True),
                                       ("vxlan10100", "down", False), ("vxlan10300", "up", False),
                                       ("vnet0", "up", False)):
            with self.subTest(iface=iface, action=action):
                self.assertEqual(run("nm-dispatch-neigh-suppress.j2", iface, action),
                                 [f"link set dev {iface} neigh_suppress on learning off"] if changed else [])

    def test_trunk_vlans_changes_only_stale_and_missing_vlans_on_trunk_br(self):
        vlans = "port vlan-id\ntrunk-br 1 PVID Egress Untagged\n 100\n 300\n"
        self.assertEqual(run("nm-dispatch-trunk-vlans.j2", "trunk-br", "up", vlans),
                         ["vlan del vid 300 dev trunk-br self", "vlan add vid 200 dev trunk-br self"])
        for iface, action in (("br0", "up"), ("trunk-br", "down")):
            with self.subTest(iface=iface, action=action):
                self.assertEqual(run("nm-dispatch-trunk-vlans.j2", iface, action, vlans), [])
