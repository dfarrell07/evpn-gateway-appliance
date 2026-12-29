"""Run the teardown probe on a relay or an appliance with its commands stubbed and /etc under a temp dir."""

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
NMCLI = """#!/bin/sh
cat "$D/profiles"
"""
IP = """#!/bin/sh
case "$*" in
"-4 rule show") cat "$D/rules4" ;;
"-6 rule show") [ "$IP6_RC" = 0 ] || exit "$IP6_RC"; cat "$D/rules6" ;;
esac
"""
GREP_ERROR = """#!/bin/sh
exit 2
"""
EMPTY = "frr defaults traditional\nlog stdout\n"
BGP = "router bgp 65001\n bgp router-id 192.0.2.1\n"


def probe(running=EMPTY, saved=EMPTY, systemctl_rc=0, active="inactive", unit_file="disabled",
          appliance=False, rules4="0:\tfrom all lookup local\n", rules6="0:\tfrom all lookup local\n",
          ipv6=True, ip6_rc=0, profiles="", grep_error=False, files=(), links=(), trunk=True, enslaved=False):
    task = yaml.safe_load(TASKS.read_text())[0]
    env = jinja2.Environment()
    env.filters["quote"] = shlex.quote
    with tempfile.TemporaryDirectory() as d:
        root = Path(d, "root")
        for sub in ("etc/frr", "etc/wireguard", "sys/class/net/eth1", "proc/net"):
            (root / sub).mkdir(parents=True)
        if ipv6:
            (root / "proc/net/if_inet6").write_text("")
        if saved is not None:
            (root / "etc/frr/frr.conf").write_text(saved)
        if not trunk:
            (root / "sys/class/net/eth1").rmdir()
        if enslaved:
            (root / "sys/class/net/eth1/master").write_text("")
        for link in links:
            (root / "sys/class/net" / link).mkdir()
        for name in files:
            (root / name.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
            (root / name.lstrip("/")).write_text("")
        for name, content in (("running", running), ("profiles", profiles), ("rules4", rules4), ("rules6", rules6)):
            Path(d, name).write_text(content)
        for name, body in (("systemctl", SYSTEMCTL), ("podman", PODMAN), ("nmcli", NMCLI), ("ip", IP)):
            Path(d, name).write_text(body)
            Path(d, name).chmod(0o755)
        if grep_error:
            Path(d, "grep").write_text(GREP_ERROR)
            Path(d, "grep").chmod(0o755)
        script = env.from_string(task["ansible.builtin.shell"]).render(
            inventory_hostname="appliance" if appliance else "relay",
            groups={"onprem": ["appliance"]}, evpn_trunk_interface="eth1")
        for path in ("/etc/", "/sys/class/net/", "/proc/net/", "/var/lib/"):
            script = script.replace(path, f"{root}{path}")
        run_env = dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d,
                       SYSTEMCTL_RC=str(systemctl_rc), ACTIVE=active, UNIT_FILE=unit_file,
                       IP6_RC=str(ip6_rc))
        result = subprocess.run(["timeout", "30s", "bash", "-c", script], capture_output=True,
                                text=True, env=run_env, check=False)
        return result.returncode, [line.replace(str(root), "") for line in result.stdout.splitlines()]


class TeardownState(unittest.TestCase):
    def test_a_clean_relay_reports_nothing(self):
        self.assertEqual(probe(), (0, []))

    def test_running_leftovers_are_reported(self):
        rc, lines = probe(running=EMPTY + BGP)
        self.assertEqual(rc, 0)
        self.assertEqual(lines, ["frr router bgp 65001"])

    def test_saved_only_leftovers_are_reported_with_the_running_checks(self):
        # The running config is clean, but FRR would load this on its next restart.
        for leftover, expected in (
            (BGP, "router bgp 65001"),
            ("ip route 198.51.100.0/24 blackhole\n", "ip route 198.51.100.0/24 blackhole"),
            ("ip route 198.51.100.0/24 192.0.2.1\n", "ip route 198.51.100.0/24 192.0.2.1"),
            ("ipv6 route 2001:db8::/64 Null0\n", "ipv6 route 2001:db8::/64 Null0"),
            ("ip prefix-list EGA-IN seq 5 permit any\n", "ip prefix-list EGA-IN seq 5 permit any"),
            ("  vni 10010\n", "  vni 10010"),
            ("interface eth1\n evpn mh es-id 1\n", " evpn mh es-id 1"),
        ):
            with self.subTest(leftover=leftover):
                rc, lines = probe(saved=EMPTY + leftover)
                self.assertEqual(rc, 0)
                self.assertEqual(lines, [f"saved frr.conf {expected}"])

    def test_a_failed_filter_is_not_a_clean_teardown(self):
        rc, _ = probe(grep_error=True)
        self.assertEqual(rc, 2)

    def test_an_active_or_enabled_wireguard_unit_is_reported(self):
        self.assertEqual(probe(active="active"), (0, ["wg-quick@wg0 active"]))
        self.assertEqual(probe(unit_file="enabled"), (0, ["wg-quick@wg0 enabled"]))

    def test_a_failed_systemctl_query_is_not_a_clean_teardown(self):
        rc, _ = probe(systemctl_rc=1)
        self.assertNotEqual(rc, 0)


class ApplianceTeardownState(unittest.TestCase):
    def test_a_clean_appliance_reports_nothing(self):
        self.assertEqual(probe(appliance=True), (0, []))

    def test_leftover_profiles_and_policy_rules_are_reported(self):
        rc, lines = probe(appliance=True, profiles="ega-trunk\nWired connection 1\n",
                          rules4="3001:\tfrom all lookup 100\n", rules6="3002:\tfrom all lookup 100\n")
        self.assertEqual(rc, 0)
        self.assertEqual(lines, ["profile ega-trunk", "rule 3001:\tfrom all lookup 100",
                                 "rule 3002:\tfrom all lookup 100"])

    def test_a_node_with_ipv6_off_has_no_ipv6_rules_to_show(self):
        # With ipv6.disable=1 `ip -6 rule show` fails and /proc/net/if_inet6 is absent.
        self.assertEqual(probe(appliance=True, ipv6=False, ip6_rc=2), (0, []))

    def test_a_failed_ipv6_rule_query_with_ipv6_on_is_not_a_clean_teardown(self):
        rc, _ = probe(appliance=True, ip6_rc=2)
        self.assertNotEqual(rc, 0)

    def test_leftover_files_and_links_are_reported(self):
        # Every path the probe lists is one the teardown must remove; a probe line that went missing fails here.
        paths = ["/var/lib/ega", "/etc/ega/es-fdb-flush.sh",
                 "/etc/systemd/system/frr-container.service.d/50-ega-es-flush.conf",
                 "/etc/NetworkManager/dispatcher.d/90-ega-neigh-suppress",
                 "/etc/NetworkManager/dispatcher.d/90-ega-trunk-vlans", "/etc/ipsec.d/ega-aws.conf",
                 "/etc/ipsec.d/ega-aws.secrets", "/etc/ipsec.d/ega-aws.applied", "/etc/ipsec.d/ega-aws-link",
                 "/etc/systemd/system/ipsec.service.d/ega-aws.conf"]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(probe(appliance=True, files=[path]), (0, [f"file {path}"]))
        for link in ("ega-trunk", "trunk-br", "trunk-bond0", "trunk.100", "vxlan10"):
            with self.subTest(link=link):
                self.assertEqual(probe(appliance=True, links=[link]), (0, [f"link {link}"]))
        # An unrelated interface is not a leftover.
        self.assertEqual(probe(appliance=True, links=["eth2"]), (0, []))

    def test_the_trunk_interface_must_remain_and_be_free(self):
        self.assertEqual(probe(appliance=True, trunk=False), (0, ["trunk interface eth1 is gone"]))
        self.assertEqual(probe(appliance=True, enslaved=True), (0, ["eth1 still enslaved"]))


class EveryTransportState(unittest.TestCase):
    def test_a_leftover_wireguard_file_or_link_is_reported(self):
        self.assertEqual(probe(files=["/etc/wireguard/wg0.conf"]), (0, ["file /etc/wireguard/wg0.conf"]))
        self.assertEqual(probe(links=["wg0"]), (0, ["link wg0"]))

    def test_a_missing_saved_frr_config_is_reported(self):
        self.assertEqual(probe(saved=None), (0, ["file /etc/frr/frr.conf is missing"]))

    def test_the_assertion_fails_on_any_leftover(self):
        assertion = yaml.safe_load(TASKS.read_text())[1]["ansible.builtin.assert"]["that"]
        env = jinja2.Environment()
        for lines, ok in (([], True), (["frr router bgp 65001"], False)):
            with self.subTest(lines=lines):
                self.assertEqual(env.compile_expression(assertion)(_teardown_leftovers={"stdout_lines": lines}), ok)
