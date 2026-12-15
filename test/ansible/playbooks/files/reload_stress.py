#!/usr/bin/env python3
"""Alternate frr-reload between two configurations and report whether FRR survived.

Runs on an appliance. Each round reloads the teardown configuration and then the
deployment one with `frr-reload.py --reload --overwrite`, as the evpn_frr role does,
inside the running `frr` container. A reload that fails or times out, or an FRR daemon
whose PID differs from the last one seen (it aborted and watchfrr restarted it), is a
failure, recorded with the crash logs FRR wrote under /var/tmp/frr during the run.
Optional busy loops add CPU load, which the mgmtd abort in FRR 10.4.3 (mgmt_txn.c
`assert(txn->commit_cfg_req)`) needs to show up.

Prints one JSON summary and exits 1 if any reload failed.
"""

import argparse
import json
import os
import signal
import subprocess
import sys

DAEMONS = ("mgmtd", "zebra", "bgpd")
REQUIRED = ("zebra", "bgpd")  # mgmtd exists only from FRR 9
TIMEOUT = 120
CRASHLOGS = 'for f in /var/tmp/frr/*/crashlog; do [ -e "$f" ] && echo "$f"; done'


def frr(*argv):
    try:
        return subprocess.run(["podman", "exec", "frr", *argv], capture_output=True, text=True,
                              check=False, timeout=TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout or ""
        # The timeout kills only the podman client; stop a stuck frr-reload so it cannot overlap the next one.
        try:
            subprocess.run(["podman", "exec", "frr", "pkill", "-f", "frr-reload.py"], capture_output=True,
                           check=False, timeout=30)
        except subprocess.TimeoutExpired:
            pass
        return subprocess.CompletedProcess(exc.cmd, -1, out, f"timed out after {TIMEOUT}s")


def pids():
    out = {}
    for daemon in DAEMONS:
        res = frr("pidof", daemon)
        out[daemon] = res.stdout.strip() if res.returncode == 0 else ""
    return out


def crashlog_paths():
    return set(frr("sh", "-c", CRASHLOGS).stdout.split())


def crashlogs(paths):
    return "".join(f"== {p}\n{frr('cat', p).stdout}" for p in sorted(paths))


def stop(_signum, _frame):
    # Turn SIGTERM and SIGHUP (a task timeout or a dropped connection) into an exit, so the
    # finally clause still kills the busy loops.
    sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deploy", required=True, help="deployment configuration, as seen inside the frr container")
    ap.add_argument("--teardown", required=True, help="teardown configuration, as seen inside the frr container")
    ap.add_argument("--rounds", type=int, default=20)
    ap.add_argument("--load", type=int, default=0, help="busy loops to run during the rounds")
    ap.add_argument("--max-failures", type=int, default=3, help="stop once this many reloads have failed")
    args = ap.parse_args()
    if args.rounds < 1 or args.load < 0 or args.max_failures < 1:
        ap.error("--rounds and --max-failures must be at least 1, --load at least 0")

    seen = pids()
    missing = [d for d in REQUIRED if not seen[d]]
    if missing:
        sys.exit(f"cannot read the PIDs of {', '.join(missing)} in the frr container")
    known_logs = crashlog_paths()
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    # Their own process group, so one kill stops each loop and its shell.
    busy = [subprocess.Popen(["sh", "-c", "while :; do :; done"], start_new_session=True) for _ in range(args.load)]
    failures = []
    reloads = 0
    try:
        for rnd in range(1, args.rounds + 1):
            for name, path in (("teardown", args.teardown), ("deploy", args.deploy)):
                res = frr("/usr/lib/frr/frr-reload.py", "--reload", "--overwrite", path)
                after = pids()
                reloads += 1
                # A daemon seen dead ("") was already recorded; its restart is not a second failure.
                changed = sorted(d for d in DAEMONS if seen[d] and seen[d] != after[d])
                seen = after
                if res.returncode != 0 or changed:
                    logs = crashlog_paths()
                    failures.append({
                        "round": rnd,
                        "config": name,
                        "rc": res.returncode,
                        "pid_changed": changed,
                        "output_tail": (res.stdout + res.stderr)[-2000:],
                        "crashlogs": crashlogs(logs - known_logs),
                    })
                    known_logs |= logs
                if len(failures) >= args.max_failures:
                    break
            else:
                continue
            break
    finally:
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)
        for proc in busy:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.SIG_DFL)

    version = frr("sh", "-c", "/usr/lib/frr/bgpd --version | head -1").stdout.strip()
    print(json.dumps({"frr": version, "reloads": reloads, "load": args.load, "failures": failures}, indent=1))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
