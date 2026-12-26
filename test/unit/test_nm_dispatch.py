"""A trunk VLAN that cannot be read or set must fail the deploy, or its stretch silently carries no traffic."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from jinja2 import Environment

TEMPLATE = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance/templates/nm-dispatch-trunk-vlans.j2"
BRIDGE = """#!/bin/sh
echo "$*" >> "$0.calls"
case "$*" in "$FAIL"*) exit 255 ;; esac
[ "$2" != show ] || printf 'port vlan-id\\ntrunk-br 1 PVID Egress Untagged\\n 100\\n 300\\n'
"""


def dispatch(fail):
    """Reconcile the default VLAN 1, 100 and 300 to 100 and 200; return the exit status and the bridge calls."""
    script = Environment(trim_blocks=True).from_string(TEMPLATE.read_text()).render(evpn_stretches=[{"vlan": 100}, {"vlan": 200}])
    with tempfile.TemporaryDirectory() as d:
        bridge = Path(d, "bridge")
        bridge.write_text(BRIDGE)
        bridge.chmod(0o755)
        result = subprocess.run(["bash", "-c", script, "dispatcher", "trunk-br", "up"], check=False,
                                env=dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", FAIL=fail))
        return result.returncode, Path(d, "bridge.calls").read_text().splitlines()


class TrunkVlans(unittest.TestCase):
    def test_stale_vlans_are_removed_and_missing_one_added(self):
        self.assertEqual(dispatch("none"), (0, ["vlan show dev trunk-br", "vlan del vid 1 dev trunk-br self",
                                                "vlan del vid 300 dev trunk-br self", "vlan add vid 200 dev trunk-br self"]))

    def test_failed_command_fails(self):
        for command in ("vlan show", "vlan del", "vlan add"):
            with self.subTest(command=command):
                self.assertNotEqual(dispatch(command)[0], 0)
