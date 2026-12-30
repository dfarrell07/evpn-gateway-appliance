"""The access link must go down with the last uplink, come back with the first, and stay down if an administrator did it."""

import base64
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from jinja2 import Environment
import yaml

SCRIPT = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance/files/ega-es-uplink.sh"
UPLINK_PATH = SCRIPT.parents[1] / "tasks/uplink_path.yml"
DEPLOY = SCRIPT.parents[3] / "playbooks/deploy.yml"
# "up" and "down" record what the script does to the access link; each sleep starts the next step.
IP = """#!/bin/sh
case "$*" in
"-o link show dev nic up") cat "$D/admin" ;;
"link set dev gone "*|"link set dev bad "*) echo "$*" >> "$D/calls"; exit 1 ;;
"link show dev gone") exit 1 ;;
"link show dev "*) ;;
"link set dev nic "*) echo "$5" >> "$D/calls"; [ "$5" = up ] && echo up > "$D/admin" || : > "$D/admin" ;;
*) echo "$*" >> "$D/calls" ;;
esac
"""
SLEEP = """#!/bin/sh
step=$(head -n 1 "$D/steps"); sed -i 1d "$D/steps"
[ -n "$step" ] || { kill "$PPID"; exit; }
echo "${step%?}" > "$D/net/up1/carrier"; echo "${step#?}" > "$D/net/up2/carrier"
"""


def follow(steps, admin="up", args=("nic", "up1", "up2", "gone"), held=(), full=False):
    """Run the script through the steps, each the two uplinks' carriers; return its changes to the access link.

    With full, return the exit status, those changes and the markers left."""
    with tempfile.TemporaryDirectory() as d:
        for name in ("net/up1", "net/up2", "run"):
            Path(d, name).mkdir(parents=True)
        for name, text in (("ip", IP), ("sleep", SLEEP), ("steps", "\n".join(steps) + "\n"), ("calls", ""),
                           ("admin", "up\n" if admin == "up" else ""), *((f"run/ega-es-uplink.{nic}", "") for nic in held)):
            Path(d, name).write_text(text)
            Path(d, name).chmod(0o755)
        script = SCRIPT.read_text().replace("/sys/class/net", d + "/net").replace("/run/", d + "/run/")
        run = subprocess.run(["timeout", "30", "sh", "-c", script, "es-uplink.sh", *args], check=False,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d))
        calls = Path(d, "calls").read_text().splitlines()
        return (run.returncode, calls, sorted(p.name for p in Path(d, "run").iterdir())) if full else calls


class EsUplink(unittest.TestCase):
    def test_trunk_change_before_frr_failure(self):
        """A failed FRR reconcile must leave the follower running on the new NIC."""
        tasks = yaml.safe_load((UPLINK_PATH.parent / "main.yml").read_text())
        unit = running = "old"
        for task in tasks:
            if task.get("ansible.builtin.include_role", {}).get("name") == "evpn_frr":
                break  # Inject failure here.
            for step in task.get("block", [task]) + task.get("always", []):
                copy = step.get("ansible.builtin.copy", {})
                if copy.get("dest") == "/etc/systemd/system/ega-es-uplink.service":
                    self.assertIn("es-uplink.sh {{ evpn_trunk_interface }} ", copy["content"])
                    unit = "new"
                service = step.get("ansible.builtin.systemd", {})
                if service.get("name") == "ega-es-uplink.service":
                    if service["state"] == "stopped":
                        running = None
                    else:
                        self.assertTrue(service.get("daemon_reload"))
                        running = unit
        self.assertEqual(running, "new")

    def test_network_failure_resumes_the_previous_follower_if_its_topology_survives(self):
        tasks = yaml.safe_load((UPLINK_PATH.parent / "main.yml").read_text())
        network = next(task for task in tasks if task["name"] == "Configure on-prem networking")
        pause = next(task for task in network["block"] if task.get("ansible.builtin.systemd"))
        resume = next(task for task in network["rescue"] if task.get("ansible.builtin.systemd"))
        env = Environment()
        env.filters["b64decode"] = lambda value: base64.b64decode(value).decode()
        for paired, apply_rc, state, trunk, should_resume in (
                (True, 0, "active", "eth1", True),
                (True, 0, "active", "eth10", False),
                (False, 1, "active", "eth10", True),
                (False, 1, "inactive", "eth10", False),
                (False, 0, "active", "eth1", False)):
            with self.subTest(paired=paired, apply_rc=apply_rc, state=state, trunk=trunk):
                conditions = {
                    "_evpn_onprem_appliance_multihoming": paired,
                    "_evpn_onprem_appliance_nm_apply": {"rc": apply_rc},
                    pause["register"]: {"status": {"ActiveState": state}},
                    "_evpn_onprem_appliance_previous_uplink_unit": {"content": base64.b64encode(
                        b"[Service]\nExecStart=/bin/sh /etc/ega/es-uplink.sh eth1 wan0 wan1\n").decode()},
                    "evpn_trunk_interface": trunk,
                }
                self.assertEqual(all(env.compile_expression(expr)(**conditions) for expr in resume["when"]),
                                 should_resume)

    def test_failover_from_primary_to_backup_keeps_the_access_link_up(self):
        self.assertEqual(follow(["10", "00", "01", "01"]), [])
        # A deploy-time route snapshot sees only the primary and misses this failover.
        self.assertEqual(follow(["10", "00", "01", "01"], args=("nic", "up1")), ["down"])

    def test_rendered_service_tracks_the_backup_through_failover(self):
        tasks = yaml.safe_load((UPLINK_PATH.parent / "main.yml").read_text())
        unit = next(task["ansible.builtin.copy"]["content"] for task in tasks
                    if task.get("ansible.builtin.copy", {}).get("dest") == "/etc/systemd/system/ega-es-uplink.service")
        rendered = Environment().from_string(unit).render(
            evpn_trunk_interface="nic", _evpn_onprem_appliance_uplinks=["up1", "up2"])
        start = next(line for line in rendered.splitlines() if line.startswith("ExecStart="))
        shell, script, *args = shlex.split(start.removeprefix("ExecStart="))
        self.assertEqual((shell, script), ("/bin/sh", "/etc/ega/es-uplink.sh"))
        self.assertEqual(args, ["nic", "up1", "up2"])
        self.assertEqual(follow(["10", "00", "01", "01", "00", "00", "01"], args=args), ["down", "up"])

    def test_follows_the_uplinks(self):
        # Both are down before the first step, so "00" is the second sample in a row.
        self.assertEqual(follow(["00", "11", "01", "10"]), ["down", "up"])
        self.assertEqual(follow(["11", "00", "00", "01", "00", "00"]), ["down", "up", "down"])

    def test_rides_out_one_brief_flap(self):
        self.assertEqual(follow(["11", "00", "11", "00", "11"]), [])

    def test_leaves_a_link_an_administrator_took_down(self):
        self.assertEqual(follow(["00", "00", "11"], admin="down"), [])

    def test_stop_raises_every_held_link(self):
        self.assertEqual(follow([], args=("new", "--release"), held=("nic", "old"), admin="down"), ["up", "link set dev old up"])
        self.assertEqual(follow([], args=("nic", "--release"), admin="down"), [])

    def test_stop_forgets_a_link_that_is_gone(self):
        """A NIC removed or renamed while held cannot be raised; failing here would fail every later stop."""
        self.assertEqual(follow([], args=("new", "--release"), held=("gone",), admin="down", full=True),
                         (0, ["link set dev gone up"], []))

    def test_stop_reports_a_link_it_could_not_raise(self):
        """The link exists but will not come up: keep its marker, still raise the next one, and exit non-zero."""
        self.assertEqual(follow([], args=("new", "--release"), held=("bad", "old"), admin="down", full=True),
                         (1, ["link set dev bad up", "link set dev old up"], ["ega-es-uplink.bad"]))


class UplinkPath(unittest.TestCase):
    def test_runs_before_deploy_changes_a_host_and_in_the_role(self):
        plays = yaml.safe_load(DEPLOY.read_text())
        first = next(i for i, play in enumerate(plays) if play.get("hosts") == "cloud_infra")
        included = [task.get("ansible.builtin.include_role", {}).get("tasks_from")
                    for play in plays[:first] for task in play.get("tasks", [])]
        self.assertIn("uplink_path", included)
        role = yaml.safe_load((UPLINK_PATH.parent / "main.yml").read_text())
        self.assertIn("uplink_path.yml", [task.get("ansible.builtin.include_tasks") for task in role])

    def test_lists_everything_below_a_route_device(self):
        """Preflight refuses a path to AWS with the access port anywhere in this list."""
        tasks = yaml.safe_load(UPLINK_PATH.read_text())
        script = next(t for t in tasks if t["name"] == "List what carries each path to AWS")["ansible.builtin.command"]["argv"][2]
        lower = {"br9": ["eth1.50"], "eth1.50": ["eth1"], "bond0.50": ["bond0"], "bond0": ["eth1"], "eth1": [], "eth0": []}
        with tempfile.TemporaryDirectory() as d:
            for name, below in lower.items():
                Path(d, name).mkdir()
                for other in below:
                    Path(d, name, f"lower_{other}").symlink_to(Path(d, other))
            for device, expected in (("br9", "br9 eth1.50 eth1"), ("bond0.50", "bond0.50 bond0 eth1"), ("eth0", "eth0")):
                out = subprocess.run(["sh", "-c", script.replace("/sys/class/net", d), "sh", device], check=True,
                                     capture_output=True, text=True).stdout
                self.assertEqual(out.split(), expected.split())
