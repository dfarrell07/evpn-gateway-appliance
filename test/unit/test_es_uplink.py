"""The access link must go down with the last uplink, come back with the first, and stay down if an administrator did it."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance/files/ega-es-uplink.sh"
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
    def test_follows_the_uplinks(self):
        self.assertEqual(follow(["11", "01", "10"]), ["down", "up"])  # Both are down before the first step.
        self.assertEqual(follow(["11", "00", "00", "01"]), ["down", "up", "down", "up"])

    def test_leaves_a_link_an_administrator_took_down(self):
        self.assertEqual(follow(["00", "11"], admin="down"), [])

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
