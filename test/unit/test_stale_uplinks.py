"""Check which old multihoming uplinks the on-prem role keeps as bare FRR stanzas, with podman stubbed."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import jinja2
import yaml

ROLE = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance"
TASKS = ROLE / "tasks/main.yml"
NAME = "Find live interfaces FRR still tracks as multihoming uplinks"
# `lo` exists in every network namespace; the second name never does.
RUNNING = "interface lo\n evpn mh uplink\nexit\n!\ninterface ega-no-such-if0\n evpn mh uplink\nexit\n"


def scan(uplinks, running=RUNNING):
    task = next(t for t in yaml.safe_load(TASKS.read_text()) if t.get("name") == NAME)
    with tempfile.TemporaryDirectory() as d:
        stub = Path(d, "podman")
        stub.write_text(f"#!/bin/sh\ncat <<'EOF'\n{running}EOF\n")
        stub.chmod(0o755)
        env = dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", UPLINKS=uplinks)
        result = subprocess.run(["bash", "-c", task["ansible.builtin.shell"]],
                                capture_output=True, text=True, env=env, check=False)
    assert result.returncode == 0, (result.returncode, result.stderr)
    return result.stdout.splitlines()


class StaleUplinks(unittest.TestCase):
    def test_keeps_a_moved_uplink_that_still_exists(self):
        self.assertEqual(scan("eth2"), ["lo"])

    def test_skips_current_uplinks_and_missing_interfaces(self):
        self.assertEqual(scan("eth2 lo"), [])

    def test_clears_old_uplinks_without_multihoming(self):
        # A pair cut to one appliance: the scan must run, treat no uplink as current and render the bare stanza.
        tasks = yaml.safe_load(TASKS.read_text())
        task = next(t for t in tasks if t.get("name") == NAME)
        self.assertNotIn("when", task)
        env = jinja2.Environment(trim_blocks=True, undefined=jinja2.ChainableUndefined)
        single = {"_evpn_onprem_appliance_multihoming": False, "_evpn_onprem_appliance_uplinks": ["eth1"],
                  "_evpn_onprem_appliance_stale_uplinks": {"stdout_lines": ["eth1"]}}
        self.assertEqual(env.from_string(task["environment"]["UPLINKS"]).render(single), "")
        frr = env.from_string((ROLE / "templates/frr-onprem-appliance.conf.j2").read_text()).render(single)
        self.assertIn("\ninterface eth1\nexit\n", frr)
        self.assertNotIn("evpn mh", frr)


if __name__ == "__main__":
    unittest.main()
