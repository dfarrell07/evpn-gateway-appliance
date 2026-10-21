"""Fault injection for the nested smoke; these tests do not run the appliance."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).parents[1]
FAKE_PODMAN = r'''#!/usr/bin/env python3
import json, os, re, signal, sys, time
from pathlib import Path
args = sys.argv[1:]
mode = os.environ["TEST_SMOKE_MODE"]
with open(os.environ["TEST_SMOKE_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
state = Path(os.environ["TEST_SMOKE_STATE"])
restarted = state.with_suffix(".restarted")
fixture = state.with_suffix(".frr")
if args[0] == "info":
    print("v1 false" if mode == "old-cgroups" else "v2 true" if mode == "rootless" else "v2 false")
elif args[0] == "run":
    assert "--pull=never" in args and args[args.index("--network") + 1] == "none"
    # Nested systemd needs these.
    assert {"-t", "--privileged", "--cgroupns=host", "--systemd=always"} <= set(args)
    assert args[-1] == "/sbin/init"
    mounts = dict(reversed(value.rsplit(":", 2)[:2]) for flag, value in zip(args, args[1:]) if flag == "-v")
    # A later drop-in alone leaves the vendor store options, so all three names carry VFS.
    stores = {mounts.get(path) for path in ("/etc/containers/storage.conf",
                                            "/etc/containers/storage.conf.d/00-vendor.conf",
                                            "/etc/containers/storage.rootful.conf.d/00-vendor-rootful.conf")}
    assert len(stores) == 1 and None not in stores, mounts
    assert 'driver = "vfs"' in Path(stores.pop()).read_text()
    # FRR answers from the mounted fixture, as the real payload would.
    frr = Path(mounts["/etc/frr"])
    fixture.write_text(json.dumps({"daemons": (frr / "daemons").read_text(), "conf": (frr / "frr.conf").read_text()}))
    state.write_text(args[args.index("--name") + 1])
    if mode in ("signal", "interrupt"):
        os.kill(os.getppid(), signal.SIGTERM if mode == "signal" else signal.SIGINT)
    if mode.startswith("cancelled-output"):
        time.sleep(30)
    sys.exit(17 if mode.startswith("failed-run") else 0)
elif args[0] == "rm":
    assert args[-1] == state.read_text()
    if mode == "cancelled-removal":
        time.sleep(1)
    # Native Podman can raise SIGPIPE when a stop warning reaches a closed reader.
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    os.write(2, b"stopping smoke container\n")
    if mode in ("failed-cleanup", "failed-run-and-cleanup", "cancelled-output-failed-cleanup"):
        sys.exit(19)
    if mode == "hung-cleanup":
        time.sleep(30)
    state.unlink()
    print(args[-1])
elif args[0] == "inspect" and mode == "cancelled-diagnostics":
    time.sleep(30)
elif args[0] == "exec":
    cmd = args[3:] if args[1] == "-i" else args[2:]
    if mode == "exited-container" and cmd[0] != "journalctl":
        sys.exit("Error: can only create exec sessions on running containers: container state improper")
    if cmd[:2] == ["systemctl", "is-active"]:
        assert len(cmd) == 4, "must check one service at a time"
        if mode == "cancelled-probe":
            time.sleep(30)
        sys.exit(1 if mode in ("failed-service", "cancelled-diagnostics") and cmd[-1] == "frr-container.service" else 0)
    elif cmd[:4] == ["podman", "exec", "frr", "vtysh"]:
        assert cmd[4:] == ["-c", "show bgp ipv4 unicast json"]
        if mode == "failed-frr":
            sys.exit(1)
        if mode == "hung-frr":
            time.sleep(30)
        config = json.loads(fixture.read_text())
        asn = re.search(r"^router bgp (\d+)$", config["conf"], re.M)
        router_id = re.search(r"^ bgp router-id (\S+)$", config["conf"], re.M)
        if mode == "unconfigured-frr" or "bgpd=yes" not in config["daemons"].split() or not asn:
            bgp = {"warning": "Default BGP instance not found"}
        else:
            bgp = {"localAS": int(asn.group(1)), "routerId": router_id.group(1) if router_id else "0.0.0.0"}
        if mode == "wrong-frr-asn":
            bgp["localAS"] = 65001
        elif mode == "wrong-frr-router-id":
            bgp["routerId"] = "192.0.2.2"
        print("invalid JSON" if mode == "malformed-frr" else json.dumps(bgp))
    elif cmd[:3] == ["podman", "exec", "-i"] and cmd[4:6] == ["sh", "-es"]:
        print("path=/fixture")
        sys.exit(1 if mode == "missing-binary" and cmd[3] == "node_exporter" else 0)
    elif cmd[0] == "python3" and "urllib" in cmd[-1]:
        assert "ProxyHandler({})" in cmd[-1], "loopback metrics must bypass inherited proxies"
        print('unrelated_metric 1' if mode == "failed-restart-metrics" and restarted.exists()
              else 'node_exporter_build_info{version="fixture"} 1')
    elif cmd[0] == "python3":
        # Like podman exec, give the command no stdin without -i.
        if args[1] != "-i":
            os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
        os.execv(sys.executable, [sys.executable, *cmd[1:]])
    elif cmd[:2] == ["podman", "info"] and "GraphOptions" in cmd[-1]:
        print("overlay" if mode == "wrong-driver" else "vfs", 3 if mode == "inherited-store" else 0)
    elif cmd[:2] == ["podman", "info"]:
        print("vfs fixture")
    elif cmd[:2] == ["systemctl", "restart"]:
        if mode == "hung-restart":
            time.sleep(30)
        restarted.touch()
    elif cmd[0] not in ("journalctl", "systemctl", "podman"):
        sys.exit(3)
'''


class SmokeTests(unittest.TestCase):
    def test_smoke_lifecycle_and_failure_reporting(self) -> None:
        expected = {
            "success": 0, "rootless": 0, "failed-service": 1, "failed-frr": 1, "exited-container": 1,
            "unconfigured-frr": 1, "wrong-frr-asn": 1, "wrong-frr-router-id": 1, "malformed-frr": 1,
            "missing-binary": 1,
            "failed-run": 17, "failed-cleanup": 1, "failed-run-and-cleanup": 17,
            "failed-artifact-open": 1, "failed-artifact-write": 1,
            "failed-run-and-artifact-open": 17, "failed-run-and-artifact-write": 17,
            "failed-restart-metrics": 1,
            "old-cgroups": 2, "wrong-driver": 1, "inherited-store": 1, "signal": 143, "interrupt": 130,
            "hung-frr": 1, "hung-cleanup": 1, "hung-restart": 124,
            "cancelled-output": 143, "cancelled-output-failed-cleanup": 143,
            "cancelled-probe": 143, "cancelled-diagnostics": 1, "cancelled-removal": 0,
        }
        # Cancelled modes are terminated as a process group once this call starts.
        cancel_after = {
            "cancelled-output": lambda call: call[0] == "run" and state.exists(),
            "cancelled-output-failed-cleanup": lambda call: call[0] == "run" and state.exists(),
            "cancelled-probe": lambda call: "is-active" in call,
            "cancelled-diagnostics": lambda call: call[0] == "inspect",
            # A signal during removal must not end its log reader and SIGPIPE Podman mid-removal.
            "cancelled-removal": lambda call: call[0] == "rm",
        }
        with tempfile.TemporaryDirectory(prefix="ega smoke ") as temporary:
            directory = Path(temporary)
            (directory / "podman").write_text(FAKE_PODMAN)
            (directory / "podman").chmod(0o755)
            (directory / "sleep").write_text("#!/bin/sh\nexit 0\n")
            (directory / "sleep").chmod(0o755)
            # Each clock reading advances 120s, so a 300s poll deadline allows two polls.
            (directory / "date").write_text(
                '#!/bin/sh\n[ "$*" = +%s ] || exit 99\nnow=$(cat "$TEST_SMOKE_CLOCK" 2>/dev/null || echo 0)\n'
                'echo $((now + 120)) >"$TEST_SMOKE_CLOCK"\necho "$now"\n'
            )
            (directory / "date").chmod(0o755)
            # Shorten every deadline so a hung command fails quickly, unless a mode needs the real one.
            real_timeout = shutil.which("timeout")
            (directory / "timeout").write_text(
                f'#!/usr/bin/env bash\n[[ -z ${{TEST_SMOKE_REAL_TIMEOUT:-}} ]] || exec {real_timeout} "$@"\n'
                'options=()\nwhile [[ $1 == -* ]]; do options+=("$1"); shift; done\n'
                f'shift\nexec {real_timeout} "${{options[@]}}" 3 "$@"\n'
            )
            (directory / "timeout").chmod(0o755)
            for mode, status in expected.items():
                with self.subTest(mode=mode):
                    log, state = directory / f"{mode}.jsonl", directory / f"{mode}.state"
                    artifacts, scratch = directory / f"{mode} artifacts", directory / f"{mode} tmp"
                    scratch.mkdir()
                    if "artifact" in mode:
                        artifacts.mkdir()
                        if "open" in mode:
                            (artifacts / "runtime.txt").mkdir()
                        else:
                            (artifacts / "runtime.txt").symlink_to("/dev/full")
                    command = ["bash", str(ROOT / "tools/smoke-nested.sh"), "localhost/fixture"]
                    environment = {**os.environ, "PATH": f"{directory}:{os.environ['PATH']}",
                                   "TEST_SMOKE_MODE": mode, "TEST_SMOKE_LOG": str(log),
                                   "TEST_SMOKE_STATE": str(state), "ARTIFACT_DIR": str(artifacts),
                                   "TMPDIR": str(scratch), "TEST_SMOKE_CLOCK": str(state.with_suffix(".clock"))}
                    if mode == "cancelled-probe":
                        environment["TEST_SMOKE_REAL_TIMEOUT"] = "1"

                    # Bash cannot trap a signal that was ignored when it started, as in `make verify &`.
                    def default_sigint() -> None:
                        signal.signal(signal.SIGINT, signal.SIG_DFL)
                    if mode in cancel_after:
                        # Like a remote timeout: the output reader is gone when the group is terminated.
                        process = subprocess.Popen(command, env=environment, stdout=subprocess.PIPE,
                                                   stderr=subprocess.STDOUT, start_new_session=True,
                                                   preexec_fn=default_sigint)
                        try:
                            deadline = time.monotonic() + 10
                            while time.monotonic() < deadline and not (log.exists() and any(
                                    cancel_after[mode](json.loads(line)) for line in log.read_text().splitlines())):
                                time.sleep(0.05)
                            self.assertTrue(log.exists() and any(
                                cancel_after[mode](json.loads(line)) for line in log.read_text().splitlines()),
                                "smoke did not reach the cancellation point")
                            process.stdout.close()
                            os.killpg(process.pid, signal.SIGTERM)
                            cancelled = time.monotonic()
                            result = subprocess.CompletedProcess(command, process.wait(timeout=30), "", "")
                            self.assertLess(time.monotonic() - cancelled, 10)
                        finally:
                            if process.poll() is None:
                                os.killpg(process.pid, signal.SIGKILL)
                                process.wait()
                            process.stdout.close()
                    else:
                        result = subprocess.run(command, env=environment, text=True, capture_output=True,
                                                check=False, timeout=30, preexec_fn=default_sigint)
                    self.assertEqual(result.returncode, status, result.stderr)
                    if mode == "failed-service":
                        self.assertIn("during startup", result.stderr)
                    if mode == "failed-restart-metrics":
                        self.assertIn("during restart", result.stderr)
                    if mode == "exited-container":
                        self.assertIn("container exited", result.stderr)
                    self.assertEqual(list(scratch.iterdir()), [])
                    calls = [json.loads(line) for line in log.read_text().splitlines()]
                    if mode == "old-cgroups":
                        self.assertEqual([call[0] for call in calls], ["info"])
                        continue
                    # Removal bounds systemd's stop grace.
                    self.assertEqual(calls[-1][:4], ["rm", "-f", "--time", "1"])
                    name = next(call for call in calls if call[0] == "run")
                    name = name[name.index("--name") + 1]
                    # Full inspection can contain credentials; only these fields are recorded.
                    self.assertIn(["inspect", "--format", "{{.Id}} {{.State.Status}} {{.State.ExitCode}}", name],
                                  calls[:-1])
                    self.assertIn(["logs", "--tail", "200", name], calls[:-1])
                    if "artifact" not in mode:
                        self.assertTrue((artifacts / "runtime.txt").is_file())
                    self.assertEqual(state.exists(), "cleanup" in mode)
                    if mode in ("success", "failed-restart-metrics"):
                        restarts = [call for call in calls if call[0] == "exec"
                                    and call[2:4] == ["systemctl", "restart"]]
                        self.assertEqual(len(restarts), 1)
                        self.assertEqual(restarts[0][-2:], ["frr-container.service", "node-exporter.service"])
                        inventory = [call[3:7] for call in calls if call[0] == "exec" and call[1] == "-i"
                                     and call[3:6] == ["podman", "exec", "-i"]]
                        self.assertCountEqual([entry[3] for entry in inventory],
                                              ["frr", "frr", "node_exporter", "frr"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
