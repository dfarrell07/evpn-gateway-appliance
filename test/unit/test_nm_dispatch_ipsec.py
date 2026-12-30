"""Exercise the dispatcher and one reconciliation pass without a running systemd or Libreswan."""

import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

from test_ega_aws_tunnels import failed_command, load_events, tunnels


FILES = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance/files"
CONF = """conn ega-aws-1
    right=203.0.113.1
    leftinterface-ip=169.254.10.2/30
conn ega-aws-2
    right=203.0.113.2
    leftinterface-ip=169.254.20.2/30
"""
DEFAULT = "default via 192.0.2.1 dev eth0 proto dhcp src 192.0.2.10 metric 100"
LISTEN = ("ipsec", "listen")
REPLACEMENTS = [LISTEN, *load_events(1), LISTEN, *load_events(2)]


class DispatcherTests(unittest.TestCase):
    def test_dispatcher_only_requests_the_same_nonblocking_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller = Path(tmp, "systemctl")
            controller.write_text('#!/bin/sh\nprintf "%s\\n" "$*"\n')
            controller.chmod(0o755)
            env = dict(os.environ, PATH=f"{tmp}:{os.environ['PATH']}")
            for action in ("up", "down", "dhcp4-change", "reapply", "pre-up", "dhcp6-change"):
                with self.subTest(action=action):
                    result = subprocess.run(["sh", FILES / "nm-dispatch-ipsec.sh", "eth0", action],
                                            env=env, check=True, capture_output=True, text=True, timeout=5)
                    expected = ("--no-block --job-mode=fail start ega-ipsec-reconcile.service\n"
                                if action in ("up", "down", "dhcp4-change", "reapply") else "")
                    self.assertEqual(result.stdout, expected)


class LifecycleTests(unittest.TestCase):
    def test_every_deploy_reloads_after_staging_and_restarts_the_timer_on_apply_failure(self):
        tasks = FILES.parent / "tasks"
        main = yaml.safe_load((tasks / "main.yml").read_text())
        pause = next(i for i, task in enumerate(main)
                     if task.get("ansible.builtin.include_tasks") == "ipsec_reconcile_stop.yml")
        stage = next(i for i, task in enumerate(main) if task.get("ansible.builtin.include_tasks") == "ipsec.yml")
        deploy = main[-1]
        self.assertLess(pause, stage)
        self.assertEqual(deploy["when"], "evpn_transport_type == 'aws_vpn'")
        apply = deploy["block"][0]
        self.assertIn("ega_aws_tunnels.py", apply["ansible.builtin.script"]["cmd"])
        self.assertNotIn("when", apply)
        resume = deploy["always"][0]["ansible.builtin.systemd"]
        self.assertEqual(resume["name"], "ega-ipsec-reconcile.timer")
        self.assertTrue(resume["enabled"])
        self.assertEqual(resume["state"], "started")

    def test_timer_stop_also_stops_the_oneshot_and_blocks_dispatcher_starts(self):
        service = (FILES / "ega-ipsec-reconcile.service").read_text().splitlines()
        self.assertIn("Requisite=ega-ipsec-reconcile.timer", service)
        self.assertIn("PartOf=ega-ipsec-reconcile.timer", service)
        self.assertIn("After=ega-ipsec-reconcile.timer ipsec.service", service)
        absent = yaml.safe_load((FILES.parent / "tasks/ipsec_absent.yml").read_text())
        self.assertEqual(absent[0]["ansible.builtin.include_tasks"], "ipsec_reconcile_stop.yml")
        self.assertTrue(absent[0]["vars"]["_evpn_onprem_appliance_ipsec_disabling"])

    def test_teardown_removes_the_installed_helper_and_checks_for_it(self):
        tasks = FILES.parent / "tasks"
        install = yaml.safe_load((tasks / "ipsec.yml").read_text())
        helper = next(item["dest"] for task in install for item in task.get("loop", [])
                      if isinstance(item, dict) and item.get("src") == "ega_aws_tunnels.py")
        absent = yaml.safe_load((tasks / "ipsec_absent.yml").read_text())
        removed = [path for task in absent if task.get("ansible.builtin.file", {}).get("state") == "absent"
                   for path in task.get("loop", [])]
        self.assertIn(helper, removed)
        checks = FILES.parents[3] / "test/ansible/roles/evpn_onprem_appliance_sim/tasks/teardown_check.yml"
        check = yaml.safe_load(checks.read_text())[0]["block"][0]
        self.assertIn(helper, check["loop"])

    def test_route_restore_runs_even_if_recovery_tasks_fail(self):
        fault = FILES.parents[3] / "test/ansible/roles/evpn_multihoming_test/tasks/ipsec.yml"
        tasks = yaml.safe_load(fault.read_text())
        cleanup = next(task["always"] for task in tasks if "always" in task)
        recovery = cleanup[0]
        self.assertTrue(any("ipsec auto --replace" in task.get("ansible.builtin.command", "")
                            for task in recovery.get("block", [])))
        self.assertTrue(any(task.get("ansible.builtin.systemd", {}).get("name") == "ipsec.service"
                            for task in recovery["block"]))
        self.assertTrue(any(task.get("ansible.builtin.command", "").startswith("ip -4 route replace ")
                            for task in recovery["always"]))


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        (self.directory / "ega-aws.conf").write_text(CONF)
        self.routes = DEFAULT
        self.gateway_route = "192.0.2.1 dev eth0 src 192.0.2.10 uid 0"
        self.status = dict.fromkeys((1, 2), "oriented; local: 192.0.2.99; nexthop: 192.0.2.1;")
        self.children = set()
        self.bgp = set()
        self.commands = []
        self.unreachable = set()

    def run_command(self, argv):
        self.commands.append(tuple(argv))
        if argv == ["ip", "-4", "route", "show", "default", "table", "main"]:
            return self.routes
        if argv == ["ip", "-4", "-o", "addr", "show", "dev", "eth0"]:
            return "2: eth0    inet 192.0.2.10/24 scope global eth0"
        if argv == ["ip", "-4", "-o", "route", "get", "192.0.2.1"]:
            return self.gateway_route
        if argv[:4] == ["ip", "-4", "route", "get"]:
            if int(argv[-1][-1]) in self.unreachable:
                raise tunnels.CommandError("unreachable")
            return "unicast"
        if argv == ["ipsec", "connectionstatus"]:
            lines = [f'"ega-aws-{n}":   host: {status}' for n, status in self.status.items() if status]
            return "\n".join(["Connection list:", *lines,
                              f"Total IPsec connections: loaded {len(lines)}, routed 0, active 0"])
        if argv == ["ipsec", "trafficstatus"]:
            return "\n".join(f'"ega-aws-{n}", id=\'203.0.113.{n}\'' for n in sorted(self.children))
        if argv[:4] == ["podman", "exec", "frr", "vtysh"]:
            return "{" + ",".join(f'"169.254.{10*n}.1":{{"bgpState":"Established"}}' for n in sorted(self.bgp)) + "}"
        if argv[:2] == ["ipsec", "replace"]:
            n = int(argv[-1][-1])
            self.status[n] = "oriented; local: 192.0.2.10; nexthop: 192.0.2.1;"
            self.children.discard(n)
            self.bgp.discard(n)
        elif tuple(argv) != LISTEN and argv[:3] != ["ipsec", "up", "--asynchronous"]:
            self.fail(f"unexpected command {argv}")
        return ""

    def reconcile(self):
        self.commands.clear()
        self.assertEqual(tunnels.main(["--reconcile"], runner=self.run_command, directory=self.directory), 0)
        return [cmd for cmd in self.commands if cmd[:2] in (LISTEN, ("ipsec", "replace"), ("ipsec", "up"))]

    def test_point_to_point_default_route_uses_the_peer_as_gateway(self):
        self.routes = "default dev ppp0 scope link"
        run = self.run_command

        def ppp(argv):
            if argv == ["ip", "-4", "-o", "addr", "show", "dev", "ppp0"]:
                return "7: ppp0    inet 192.0.2.10 peer 192.0.2.1/32 scope global ppp0"
            return run(argv)

        self.run_command = ppp
        self.assertEqual(self.reconcile(), REPLACEMENTS)

    def test_hidden_addresses_retry_only_tunnels_without_a_child_sa(self):
        self.status = dict.fromkeys((1, 2), "oriented; local: <address>; nexthop: <address>;")
        self.children = self.bgp = {2}
        self.assertEqual(self.reconcile(), [LISTEN, *load_events(1)])

    def test_deleted_connection_is_retried_on_the_next_pass(self):
        self.children = {2}
        self.bgp = {2}
        run = self.run_command

        def fail_after_delete(argv):
            if argv == ["ipsec", "replace", "ega-aws-1"]:
                self.status[1] = None
                raise tunnels.CommandError("replace failed after deletion")
            return run(argv)

        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(tunnels.main(["--reconcile"], runner=fail_after_delete, directory=self.directory), 1)
        self.assertIn("replace failed after deletion", errors.getvalue())
        self.assertEqual(self.reconcile(), [LISTEN, *load_events(1)])

    def test_a_failed_status_query_cannot_be_treated_as_a_missing_connection(self):
        run = self.run_command

        def unavailable(argv):
            if argv[:2] == ["ipsec", "connectionstatus"]:
                self.commands.append(tuple(argv))
                raise tunnels.CommandError("status unavailable")
            return run(argv)

        self.assertEqual(tunnels.main(["--reconcile"], runner=unavailable, directory=self.directory), 0)
        self.assertFalse(any(cmd[:2] in (LISTEN, ("ipsec", "replace"), ("ipsec", "up"))
                             for cmd in self.commands))

    def test_late_address_recovers_both_then_becomes_a_read_only_check(self):
        self.status = dict.fromkeys((1, 2), "unoriented; left: %any;")
        self.routes = "default via 169.254.0.1 dev ipsec1\n" + DEFAULT
        self.assertEqual(self.reconcile(), REPLACEMENTS)
        self.assertEqual(self.reconcile(), [])
        self.assertEqual(len(self.commands), 3)

    def test_late_address_recovers_both_after_deploy_times_out(self):
        self.routes = ""
        self.status = dict.fromkeys((1, 2))
        elapsed = 0

        def run(argv):
            if argv == ["ipsec", "rereadsecrets"]:
                return ""
            if argv[:2] == ["ipsec", "replace"] and not self.routes:
                self.status[int(argv[-1][-1])] = "unoriented; left: %any;"
                return ""
            if argv[:3] == ["ipsec", "up", "--asynchronous"]:
                if not self.routes:
                    with failed_command(subprocess.CalledProcessError(22, argv)):
                        return tunnels.run_command(argv)
                number = int(argv[-1][-1])
                self.children.add(number)
                self.bgp.add(number)
            return self.run_command(argv)

        def sleep(seconds):
            nonlocal elapsed
            elapsed += seconds

        args = ["--tunnel", "1", "169.254.10.1", "203.0.113.1",
                "--tunnel", "2", "169.254.20.1", "203.0.113.2"]
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(tunnels.main(args, runner=run, sleep=sleep, monotonic=lambda: elapsed,
                                          directory=self.directory), 1)
        self.assertIn("Neither ega-aws-1 nor ega-aws-2 came up", errors.getvalue())
        self.assertEqual(elapsed, 90)
        self.assertTrue(all(status.startswith("unoriented;") for status in self.status.values()))
        self.assertEqual(self.reconcile(), [])

        self.routes = DEFAULT
        self.commands.clear()
        self.assertEqual(tunnels.main(["--reconcile"], runner=run, directory=self.directory), 0)
        self.assertEqual(self.children, {1, 2})
        self.assertEqual(self.bgp, {1, 2})
        self.assertEqual(self.reconcile(), [])

    def test_periodic_pass_protects_the_survivor_until_other_peer_is_ready_or_it_dies(self):
        self.children = {2}
        self.bgp = {2}
        self.assertEqual(self.reconcile(), [LISTEN, *load_events(1)])
        # Even a Child SA on the reloaded address is insufficient while BGP recovers.
        self.children.add(1)
        for _ in range(3):
            self.assertEqual(self.reconcile(), [])
        self.bgp.add(1)
        self.assertEqual(self.reconcile(), [LISTEN, *load_events(2)])
        # An old SA can also disappear between periodic passes without a local link event.
        self.status[1] = "oriented; local: 192.0.2.99:4500; nexthop: 192.0.2.1;"
        self.assertEqual(self.reconcile(), [])
        self.children.clear()
        self.assertEqual(self.reconcile(), [LISTEN, *load_events(1)])

    def test_last_child_is_protected_even_if_its_bgp_cannot_be_matched(self):
        self.children = {1}
        self.assertEqual(self.reconcile(), [LISTEN, *load_events(2)])

    def test_missing_or_unusable_routes_are_left_alone(self):
        self.routes = "default dev eth0\n" + DEFAULT
        self.assertEqual(self.reconcile(), [])
        self.routes = DEFAULT
        self.gateway_route = "192.0.2.1 dev eth0 table 99 src 192.0.2.10"
        self.assertEqual(self.reconcile(), [])
        self.gateway_route = "192.0.2.1 dev eth0 src 192.0.2.10"
        self.unreachable = {1, 2}
        self.assertEqual(self.reconcile(), [])


if __name__ == "__main__":
    unittest.main()
