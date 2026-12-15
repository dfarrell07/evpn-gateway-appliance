"""Check that the reload stress helper reports failed reloads and FRR daemon restarts, with podman stubbed."""

import ast
import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "test/ansible/playbooks/files/reload_stress.py"
# `podman exec frr ...` stubbed. PIDs come from $STATE/pids, and `pidof` finds nothing (exit 1) when
# $NO_PIDOF is set or the PID is empty, and fails to run (exit 125) when $PROBE_FAIL is set.
# `podman inspect` prints $STATE/ident, which the reload numbered $REPLACE_AT changes, and fails when
# $NO_INSPECT is set. The reload numbered $SLEEP_AT hangs; `pgrep` then reports it still running
# when $STUCK is set.
# The reloads numbered in $FAIL_AT exit 1. The one numbered $RESTART_AT gives mgmtd a new PID and
# writes a crash log. $AFTER_RELOAD restarts zebra right after that reload returns. $DEAD_AT leaves
# bgpd dead after that reload; the next reload restarts it. Crash logs are
# files under $STATE/crash, listed by the helper's shell loop.
STUB = """#!/usr/bin/env python3
import json, os, sys
state = os.environ["STATE"]
crash = os.path.join(state, "crash")
if sys.argv[1] == "inspect":
    if os.environ.get("NO_INSPECT"):
        sys.exit(1)
    print(open(os.path.join(state, "ident")).read())
    sys.exit(0)
argv = sys.argv[3:]
pids = json.load(open(os.path.join(state, "pids")))
def save():
    json.dump(pids, open(os.path.join(state, "pids"), "w"))
if argv[0] == "pkill":
    sys.exit(0)
elif argv[0] == "pgrep":
    sys.exit(0 if os.environ.get("STUCK") else 1)
elif argv[0] == "pidof":
    if os.environ.get("PROBE_FAIL"):
        sys.exit(125)
    if os.environ.get("NO_PIDOF") or not pids[argv[1]]:
        sys.exit(1)
    print(pids[argv[1]])
elif argv == ["vtysh", "-c", "show running-config"]:
    print("frr defaults traditional")
    if open(os.path.join(state, "applied")).read() == "/d.conf":
        print("router bgp 65044")
elif argv[0].endswith("frr-reload.py"):
    count_file = os.path.join(state, "count")
    n = int(open(count_file).read()) + 1 if os.path.exists(count_file) else 1
    open(count_file, "w").write(str(n))
    open(os.path.join(state, "reloads"), "a").write(" ".join(argv[1:]) + "\\n")
    if str(n) == os.environ.get("SLEEP_AT"):
        import time
        time.sleep(30)
    if str(n) == os.environ.get("REPLACE_AT"):
        open(os.path.join(state, "ident"), "w").write("def456 2026-01-02")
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
    if str(n) not in os.environ.get("NOOP_AT", "").split():
        open(os.path.join(state, "applied"), "w").write(argv[-1])
elif argv[:2] == ["sh", "-c"] and "crashlog" in argv[2]:
    for name in sorted(os.listdir(crash)):
        print(f"/var/tmp/frr/{name}/crashlog")
elif argv[0] == "cat":
    print(open(os.path.join(crash, argv[1].split("/")[4])).read(), end="")
elif argv[:2] == ["sh", "-c"]:
    print("bgpd version 10.4.3")
"""


class ReloadStressTest(unittest.TestCase):
    def run_helper(self, rounds=3, old_crash=False, pids=None, extra=(), **env):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "podman"
            stub.write_text(STUB)
            stub.chmod(0o755)
            (Path(tmp) / "crash").mkdir()
            if old_crash:
                (Path(tmp) / "crash" / "bgpd.5").write_text("an earlier crash\n")
            (Path(tmp) / "pids").write_text(json.dumps(pids or {"mgmtd": "10", "zebra": "11", "bgpd": "12"}))
            (Path(tmp) / "ident").write_text("abc123 2026-01-01")
            (Path(tmp) / "applied").write_text(env.pop("INITIAL_CONFIG", "/d.conf"))
            res = subprocess.run(
                [sys.executable, str(HELPER), "--rounds", str(rounds), "--asn", "65044", "--deploy", "/d.conf", "--teardown", "/t.conf",
                 *extra],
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

    def test_zero_exit_noop_reload_fails_the_run(self):
        for ordinal, config in (("1", "teardown"), ("2", "deploy")):
            with self.subTest(config=config):
                res, summary, _ = self.run_helper(rounds=1, NOOP_AT=ordinal)
                self.assertEqual(res.returncode, 1)
                [failure] = summary["failures"]
                self.assertEqual((failure["config"], failure["rc"]), (config, 0))

    def test_zero_exit_noop_restoration_is_reported_as_failed(self):
        _, summary, _ = self.run_helper(FAIL_AT="2", NOOP_AT="3", extra=("--max-failures", "1"))
        self.assertFalse(summary["restore"]["ok"])

    def test_a_run_without_a_deployed_baseline_cannot_pass(self):
        res, _, reloads = self.run_helper(rounds=1, INITIAL_CONFIG="/t.conf", NOOP_AT="1")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(reloads, [])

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

    def test_absent_daemons_fail_before_any_reload(self):
        res, summary, reloads = self.run_helper(NO_PIDOF="1")
        self.assertEqual(res.returncode, 1)
        self.assertIsNone(summary)
        self.assertEqual(reloads, [])
        self.assertIn("no PID for mgmtd, zebra, bgpd", res.stderr)

    def test_missing_mgmtd_baseline_fails_on_frr_10(self):
        res, summary, reloads = self.run_helper(pids={"mgmtd": "", "zebra": "11", "bgpd": "12"})
        self.assertEqual(res.returncode, 1)
        self.assertEqual(reloads, [])
        self.assertIn("no PID for mgmtd", res.stderr)

    def test_a_failed_probe_is_not_an_absent_process(self):
        res, summary, reloads = self.run_helper(PROBE_FAIL="1")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(reloads, [])
        self.assertIn("cannot probe the PIDs of mgmtd, zebra, bgpd", res.stderr)

    def test_unidentifiable_container_fails_before_any_reload(self):
        res, summary, reloads = self.run_helper(NO_INSPECT="1")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(reloads, [])
        self.assertIn("cannot identify the frr container", res.stderr)

    def test_replaced_container_fails_even_with_the_same_pids(self):
        res, summary, _ = self.run_helper(REPLACE_AT="2")
        self.assertEqual(res.returncode, 1)
        [failure] = summary["failures"]
        self.assertEqual((failure["round"], failure["config"], failure["pid_changed"]), (1, "deploy", []))
        self.assertTrue(failure["container_changed"])

    def test_stopped_run_restores_the_deployed_configuration(self):
        res, summary, reloads = self.run_helper(FAIL_AT="1", extra=("--max-failures", "1"))
        self.assertEqual(res.returncode, 1)
        self.assertEqual(reloads, ["--reload --overwrite /t.conf", "--reload --overwrite /d.conf"])
        self.assertTrue(summary["restore"]["ok"])

    def test_failed_deploy_reload_is_reloaded_again(self):
        res, summary, reloads = self.run_helper(FAIL_AT="2", extra=("--max-failures", "1"))
        self.assertEqual(reloads[-1], "--reload --overwrite /d.conf")
        self.assertEqual(len(reloads), 3)
        self.assertTrue(summary["restore"]["ok"])

    def test_failed_restoration_fails_the_run_and_keeps_the_first_failure(self):
        res, summary, reloads = self.run_helper(FAIL_AT="1 2", extra=("--max-failures", "1"))
        self.assertEqual(res.returncode, 1)
        self.assertFalse(summary["restore"]["ok"])
        [failure] = summary["failures"]
        self.assertEqual((failure["round"], failure["config"]), (1, "teardown"))

    def test_clean_run_does_not_restore(self):
        _, summary, _ = self.run_helper()
        self.assertEqual(summary["restore"], {"attempted": False})

    def test_timed_out_reload_that_exited_is_a_failure_then_restored(self):
        res, summary, reloads = self.run_helper(SLEEP_AT="1", extra=("--max-failures", "1", "--reload-timeout", "1"))
        self.assertEqual(res.returncode, 1)
        [failure] = summary["failures"]
        self.assertEqual(failure["rc"], -1)
        self.assertIn("timed out after 1s", failure["output_tail"])
        self.assertTrue(summary["restore"]["ok"])

    def test_timed_out_reload_that_is_still_running_stops_everything(self):
        res, summary, reloads = self.run_helper(SLEEP_AT="1", STUCK="1", extra=("--reload-timeout", "1"))
        self.assertEqual(res.returncode, 1)
        [failure] = summary["failures"]
        self.assertIn("still running", failure["output_tail"])
        self.assertEqual(len(reloads), 1)
        self.assertFalse(summary["restore"]["attempted"])
        self.assertIn("skipped", summary["restore"])
        self.assertIs(summary["stuck"], True)

    def test_reload_that_hangs_during_the_restoration_reports_stuck(self):
        # The teardown reload fails, then the restoring reload (number 2) hangs and is still running.
        res, summary, reloads = self.run_helper(FAIL_AT="1", SLEEP_AT="2", STUCK="1",
                                                extra=("--max-failures", "1", "--reload-timeout", "1"))
        self.assertEqual(res.returncode, 1)
        self.assertEqual(len(reloads), 2)
        self.assertIs(summary["stuck"], True)

    def test_a_run_without_a_hung_reload_is_not_stuck(self):
        _, summary, _ = self.run_helper()
        self.assertIs(summary["stuck"], False)

    def test_playbook_does_not_reload_over_a_still_running_reload(self):
        # The playbook's own restoring reload would overlap the one the helper reports as still running.
        playbook = (ROOT / "test/ansible/playbooks/reload_stress.yml").read_text()
        self.assertIn("is search('\\\"stuck\\\": true')", playbook)
        [always] = re.findall(r"^      always:\n(.*?)^- name:", playbook, re.M | re.S)
        [reload] = re.findall(r"- name: Reload the deployed configuration\n(.*?)\n\n", always, re.S)
        self.assertIn("when: not reload_still_running", reload)
        self.assertIn("timeout: ", reload)

    def test_a_failing_second_worker_start_still_stops_the_first(self):
        spec = importlib.util.spec_from_file_location("reload_stress_under_test", HELPER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        started = []
        real_popen = subprocess.Popen

        def popen(*args, **kwargs):
            if started:
                raise OSError("cannot fork")
            started.append(real_popen(["sleep", "60"], start_new_session=True))
            return started[0]

        ok = subprocess.CompletedProcess([], 0, "10", "")
        with mock.patch.object(module, "frr", return_value=ok), \
                mock.patch.object(module, "config_error", return_value=None), \
                mock.patch.object(module, "container_identity", return_value="abc"), \
                mock.patch.object(module.subprocess, "Popen", popen), \
                mock.patch.object(sys, "argv", ["x", "--deploy", "/d", "--teardown", "/t", "--asn", "65044", "--load", "2"]):
            with self.assertRaises(OSError):
                module.main()
        self.assertIsNotNone(started[0].wait(timeout=5))

    def test_stops_at_max_failures(self):
        res, summary, reloads = self.run_helper(rounds=10, FAIL_AT="1 2 3 4 5 6")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(len(reloads), 4)  # three failed reloads, then the restoration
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
