"""Check that the reload stress helper reports failed reloads and FRR daemon restarts, with podman stubbed."""

import ast
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "test/ansible/playbooks/files/reload_stress.py"
# `podman exec frr ...` stubbed. PIDs come from $STATE/pids, and `pidof` fails when $NO_PIDOF is set.
# The reloads numbered in $FAIL_AT exit 1. The one numbered $RESTART_AT gives mgmtd a new PID and
# writes a crash log. $AFTER_RELOAD restarts zebra right after that reload returns. $DEAD_AT leaves
# bgpd dead after that reload; the next reload restarts it. Crash logs are
# files under $STATE/crash, listed by the helper's shell loop.
STUB = """#!/usr/bin/env python3
import json, os, sys
state = os.environ["STATE"]
crash = os.path.join(state, "crash")
argv = sys.argv[3:]
pids = json.load(open(os.path.join(state, "pids")))
def save():
    json.dump(pids, open(os.path.join(state, "pids"), "w"))
if argv[0] == "pidof":
    if os.environ.get("NO_PIDOF") or not pids[argv[1]]:
        sys.exit(1)
    print(pids[argv[1]])
elif argv[0].endswith("frr-reload.py"):
    count_file = os.path.join(state, "count")
    n = int(open(count_file).read()) + 1 if os.path.exists(count_file) else 1
    open(count_file, "w").write(str(n))
    open(os.path.join(state, "reloads"), "a").write(" ".join(argv[1:]) + "\\n")
    if str(n) == os.environ.get("RESTART_AT"):
        pids["mgmtd"] = str(int(pids["mgmtd"]) + 1)
        save()
        open(os.path.join(crash, "mgmtd.10"), "w").write("assertion (txn->commit_cfg_req) failed\\n")
    if str(n) == os.environ.get("AFTER_RELOAD"):
        pids["zebra"] = str(int(pids["zebra"]) + 1)
        save()
    if pids["bgpd"] == "":
        pids["bgpd"] = "99"
        save()
    if str(n) == os.environ.get("DEAD_AT"):
        pids["bgpd"] = ""
        save()
    if str(n) in os.environ.get("FAIL_AT", "").split():
        print("error reading from mgmtd")
        sys.exit(1)
elif argv[:2] == ["sh", "-c"] and "crashlog" in argv[2]:
    for name in sorted(os.listdir(crash)):
        print(f"/var/tmp/frr/{name}/crashlog")
elif argv[0] == "cat":
    print(open(os.path.join(crash, argv[1].split("/")[4])).read(), end="")
elif argv[:2] == ["sh", "-c"]:
    print("bgpd version 10.4.3")
"""


class ReloadStressTest(unittest.TestCase):
    def run_helper(self, rounds=3, old_crash=False, **env):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "podman"
            stub.write_text(STUB)
            stub.chmod(0o755)
            (Path(tmp) / "crash").mkdir()
            if old_crash:
                (Path(tmp) / "crash" / "bgpd.5").write_text("an earlier crash\n")
            (Path(tmp) / "pids").write_text(json.dumps({"mgmtd": "10", "zebra": "11", "bgpd": "12"}))
            res = subprocess.run(
                [sys.executable, str(HELPER), "--rounds", str(rounds), "--deploy", "/d.conf", "--teardown", "/t.conf"],
                capture_output=True, text=True, check=False,
                env={**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}", "STATE": tmp, **env})
            reloads_file = Path(tmp) / "reloads"
            reloads = reloads_file.read_text().splitlines() if reloads_file.exists() else []
        summary = json.loads(res.stdout) if res.stdout else None
        return res, summary, reloads

    def test_clean_run_alternates_and_ends_on_deploy(self):
        res, summary, reloads = self.run_helper()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(summary["reloads"], 6)
        self.assertEqual(summary["failures"], [])
        self.assertEqual(summary["frr"], "bgpd version 10.4.3")
        self.assertEqual(reloads, ["--reload --overwrite /t.conf", "--reload --overwrite /d.conf"] * 3)

    def test_failed_reload_fails_the_run(self):
        res, summary, _ = self.run_helper(FAIL_AT="3")
        self.assertEqual(res.returncode, 1)
        [failure] = summary["failures"]
        self.assertEqual((failure["round"], failure["config"], failure["rc"]), (2, "teardown", 1))
        self.assertEqual(failure["pid_changed"], [])
        self.assertIn("error reading from mgmtd", failure["output_tail"])

    def test_daemon_restart_reports_only_new_crash_logs(self):
        res, summary, _ = self.run_helper(RESTART_AT="2", old_crash=True)
        self.assertEqual(res.returncode, 1)
        [failure] = summary["failures"]
        self.assertEqual((failure["round"], failure["config"], failure["rc"]), (1, "deploy", 0))
        self.assertEqual(failure["pid_changed"], ["mgmtd"])
        self.assertIn("commit_cfg_req", failure["crashlogs"])
        self.assertNotIn("an earlier crash", failure["crashlogs"])

    def test_restart_after_a_reload_returns_is_caught(self):
        # zebra's new PID is first seen after reload 3, so the failure is recorded there: no gap between reloads.
        res, summary, _ = self.run_helper(AFTER_RELOAD="3")
        self.assertEqual(res.returncode, 1)
        [failure] = summary["failures"]
        self.assertEqual(failure["pid_changed"], ["zebra"])

    def test_daemon_seen_dead_counts_once(self):
        res, summary, _ = self.run_helper(DEAD_AT="2")
        self.assertEqual(res.returncode, 1)
        [failure] = summary["failures"]
        self.assertEqual((failure["round"], failure["config"], failure["pid_changed"]), (1, "deploy", ["bgpd"]))

    def test_unreadable_pids_fail_before_any_reload(self):
        res, summary, reloads = self.run_helper(NO_PIDOF="1")
        self.assertEqual(res.returncode, 1)
        self.assertIsNone(summary)
        self.assertEqual(reloads, [])
        self.assertIn("cannot read the PIDs of zebra, bgpd", res.stderr)

    def test_stops_at_max_failures(self):
        res, summary, reloads = self.run_helper(rounds=10, FAIL_AT="1 2 3 4 5 6")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(len(reloads), 3)
        self.assertEqual(len(summary["failures"]), 3)

    def test_rejects_zero_rounds(self):
        res, _, reloads = self.run_helper(rounds=0)
        self.assertEqual(res.returncode, 2)
        self.assertEqual(reloads, [])

    def test_playbook_baseline_matches_the_role(self):
        # The playbook writes the teardown baseline inline; it must stay what evpn_frr applies.
        playbook = (ROOT / "test/ansible/playbooks/reload_stress.yml").read_text()
        [quoted] = re.findall(r'^ +content: ("frr defaults.*")$', playbook, re.M)
        content = ast.literal_eval(quoted)
        self.assertEqual(content, (ROOT / "ansible/roles/evpn_frr/files/empty.conf").read_text())


if __name__ == "__main__":
    unittest.main()
