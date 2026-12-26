"""Check that the VXLAN dispatcher fails when either of its commands fails.

The role runs the dispatcher directly after each apply and relies on its exit status: the bridge command sets
neigh_suppress, and the ip command sets DF. A failure of the first must not be hidden by the second succeeding.
"""

from pathlib import Path
import os
import stat
import subprocess
import tempfile
import unittest

import jinja2

TEMPLATE = (Path(__file__).resolve().parents[2]
            / "ansible/roles/evpn_onprem_appliance/templates/nm-dispatch-neigh-suppress.j2")


def run(bridge_ok, ip_ok, iface="vxlan10100", action="up", mtu_controls=True):
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters["bool"] = bool  # Ansible's filter; the value is already a bool here
    script = env.from_string(TEMPLATE.read_text()).render(
        evpn_stretches=[{"vlan": 100}], _evpn_onprem_appliance_mtu_controls=mtu_controls)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for name, ok in (("bridge", bridge_ok), ("ip", ip_ok)):
            stub = tmp / name
            stub.write_text(f"#!/bin/sh\necho {name} \"$@\" >> {tmp}/calls\nexit {0 if ok else 1}\n")
            stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        dispatcher = tmp / "dispatch"
        dispatcher.write_text(script)
        result = subprocess.run(["bash", str(dispatcher), iface, action], env={**os.environ, "PATH": f"{tmp}:/usr/bin:/bin"},
                                capture_output=True, text=True)
        calls = (tmp / "calls").read_text().splitlines() if (tmp / "calls").exists() else []
        return result.returncode, calls


class NeighSuppressDispatcher(unittest.TestCase):
    def test_both_commands_succeed(self):
        rc, calls = run(True, True)
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 2)
        self.assertIn("df set", calls[1])

    def test_a_failed_bridge_command_fails_the_script_but_still_sets_df(self):
        rc, calls = run(False, True)
        self.assertNotEqual(rc, 0)
        self.assertEqual(len(calls), 2)
        self.assertIn("df set", calls[1])

    def test_a_failed_df_command_fails_the_script(self):
        rc, _ = run(True, False)
        self.assertNotEqual(rc, 0)

    def test_safe_mode_unsets_df(self):
        _, calls = run(True, True, mtu_controls=False)
        self.assertIn("df unset", calls[1])

    def test_other_interfaces_and_actions_are_left_alone(self):
        for iface, action in (("eth0", "up"), ("vxlan10100", "down")):
            rc, calls = run(False, False, iface=iface, action=action)
            self.assertEqual((rc, calls), (0, []))


if __name__ == "__main__":
    unittest.main()
