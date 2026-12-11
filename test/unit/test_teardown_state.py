"""Run the teardown probe on a relay with systemctl and podman stubbed and /etc under a temp dir."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

import jinja2
import yaml

TASKS = (Path(__file__).resolve().parents[2]
         / "test/ansible/roles/evpn_onprem_appliance_sim/tasks/teardown_state.yml")
SYSTEMCTL = """#!/bin/sh
[ "$SYSTEMCTL_RC" = 0 ] || exit "$SYSTEMCTL_RC"
case "$*" in
*ActiveState*) echo "$ACTIVE" ;;
*UnitFileState*) echo "$UNIT_FILE" ;;
esac
"""
PODMAN = """#!/bin/sh
cat "$D/running"
"""
EMPTY = "frr defaults traditional\nlog stdout\n"
BGP = "router bgp 65001\n bgp router-id 192.0.2.1\n"


def probe(running=EMPTY, saved=EMPTY, systemctl_rc=0, active="inactive", unit_file="disabled"):
    task = yaml.safe_load(TASKS.read_text())[0]
    env = jinja2.Environment()
    env.filters["quote"] = shlex.quote
    with tempfile.TemporaryDirectory() as d:
        root = Path(d, "root")
        for sub in ("etc/frr", "etc/wireguard", "sys/class/net"):
            (root / sub).mkdir(parents=True)
        (root / "etc/frr/frr.conf").write_text(saved)
        Path(d, "running").write_text(running)
        for name, body in (("systemctl", SYSTEMCTL), ("podman", PODMAN)):
            Path(d, name).write_text(body)
            Path(d, name).chmod(0o755)
        script = env.from_string(task["ansible.builtin.shell"]).render(
            inventory_hostname="relay", groups={"onprem_appliances": ["appliance"]},
            trunk_interface="eth1")
        script = script.replace("/etc/", f"{root}/etc/").replace("/sys/class/net/", f"{root}/sys/class/net/")
        run_env = dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d,
                       SYSTEMCTL_RC=str(systemctl_rc), ACTIVE=active, UNIT_FILE=unit_file)
        result = subprocess.run(["timeout", "30s", "bash", "-c", script], capture_output=True,
                                text=True, env=run_env, check=False)
        return result.returncode, result.stdout.splitlines()


class TeardownState(unittest.TestCase):
    def test_a_clean_relay_reports_nothing(self):
        self.assertEqual(probe(), (0, []))

    def test_running_leftovers_are_reported(self):
        rc, lines = probe(running=EMPTY + BGP)
        self.assertEqual(rc, 0)
        self.assertEqual(lines, ["frr router bgp 65001"])

    def test_saved_only_leftovers_are_reported_with_the_running_checks(self):
        # The running config is clean, but FRR would load this on its next restart.
        for leftover in (BGP, "ip route 198.51.100.0/24 blackhole\n", "ip prefix-list EGA-IN seq 5 permit any\n",
                         "router bgp 65001\n address-family l2vpn evpn\n  vni 10010\n", "interface eth1\n evpn mh es-id 1\n"):
            with self.subTest(leftover=leftover):
                rc, lines = probe(saved=EMPTY + leftover)
                self.assertEqual(rc, 0)
                self.assertTrue(lines and all(line.startswith("saved frr.conf ") for line in lines), lines)

    def test_an_active_or_enabled_wireguard_unit_is_reported(self):
        self.assertEqual(probe(active="active"), (0, ["wg-quick@wg0 active"]))
        self.assertEqual(probe(unit_file="enabled"), (0, ["wg-quick@wg0 enabled"]))

    def test_a_failed_systemctl_query_is_not_a_clean_teardown(self):
        rc, _ = probe(systemctl_rc=1)
        self.assertNotEqual(rc, 0)
