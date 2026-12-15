#!/usr/bin/env python3
"""Alternate frr-reload between two configurations and report whether FRR survived.

Runs on an appliance. Each round reloads the teardown configuration and then the
deployment one with `frr-reload.py --reload --overwrite`, as the evpn_frr role does,
inside the running `frr` container. A reload that fails or times out, an FRR daemon
whose PID differs from the last one seen (it aborted and watchfrr restarted it), a
daemon whose PID cannot be probed, or a different `frr` container (PIDs are local to a
container, so a replacement can reuse them) is a failure, recorded with the crash logs FRR
wrote under /var/tmp/frr during the run. The deployed BGP instance must disappear on
teardown and return on deployment.
Optional busy loops add CPU load, which the mgmtd abort in FRR 10.4.3 (mgmt_txn.c
`assert(txn->commit_cfg_req)`) may need to show up; no recorded run has shown it yet.

When the run stops anywhere but on a successful reload of the deployment configuration, the
helper reloads that configuration once more (bounded by the reload timeout) and reports
whether it took. Prints one JSON summary and exits 1 if any reload failed.
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time

DAEMONS = ("mgmtd", "zebra", "bgpd")
BASELINE_NEEDS = DAEMONS  # FRR 9 and later run mgmtd; the image pins 10.4.3, where it is the daemon under test
TIMEOUT = 120
GONE_WAIT = 5  # seconds to wait for a timed-out frr-reload.py to exit
RELOAD = "/usr/lib/frr/frr-reload.py"
CRASHLOGS = 'for f in /var/tmp/frr/*/crashlog; do [ -e "$f" ] && echo "$f"; done'
STUCK = False  # a timed-out reload is still running, so nothing else may reload


def frr(*argv):
    global STUCK
    try:
        return subprocess.run(["podman", "exec", "frr", *argv], capture_output=True, text=True,
                              check=False, timeout=TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout or ""
        # The timeout kills only the podman client; stop a stuck frr-reload so it cannot overlap the next one.
        message = f"timed out after {TIMEOUT}s"
        try:
            subprocess.run(["podman", "exec", "frr", "pkill", "-f", "frr-reload.py"], capture_output=True,
                           check=False, timeout=30)
            for _ in range(GONE_WAIT):
                running = subprocess.run(["podman", "exec", "frr", "pgrep", "-f", "frr-reload.py"],
                                         capture_output=True, check=False, timeout=30)
                if running.returncode != 0:
                    break
                time.sleep(1)
            else:
                STUCK = True
        except subprocess.TimeoutExpired:
            STUCK = True
        if STUCK:
            message += "; frr-reload.py is still running"
        return subprocess.CompletedProcess(exc.cmd, -1, out, message)


def probe(daemon):
    """The PID, "" when pidof finds no such process, None when the probe itself failed."""
    res = frr("pidof", daemon)
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip()
    return "" if res.returncode == 1 else None


def pids():
    return {daemon: probe(daemon) for daemon in DAEMONS}


def config_error(asn, deployed):
    result = frr("vtysh", "-c", "show running-config")
    if result.returncode != 0 or not result.stdout.strip():
        return f"cannot read running configuration (rc {result.returncode}): {result.stderr[-500:]}"
    router = f"router bgp {asn}"
    if (router in result.stdout.splitlines()) != deployed:
        return f"expected {router!r} to be {'present' if deployed else 'absent'}"
    return None


def container_identity():
    """The frr container's ID and start time, or None when podman cannot say."""
    try:
        res = subprocess.run(["podman", "inspect", "--format", "{{.Id}} {{.State.StartedAt}}", "frr"],
                             capture_output=True, text=True, check=False, timeout=30)
    except subprocess.TimeoutExpired:
        return None
    return res.stdout.strip() if res.returncode == 0 and res.stdout.strip() else None


def crashlog_paths():
    return set(frr("sh", "-c", CRASHLOGS).stdout.split())


def crashlogs(paths):
    return "".join(f"== {p}\n{frr('cat', p).stdout}" for p in sorted(paths))


def stop(_signum, _frame):
    # Turn SIGTERM and SIGHUP (a task timeout or a dropped connection) into an exit, so the
    # finally clause still kills the busy loops.
    sys.exit(1)


def frr_major():
    out = frr("sh", "-c", "/usr/lib/frr/bgpd --version | head -1").stdout.strip()
    found = re.search(r"version (\d+)", out)
    return out, int(found.group(1)) if found else None


def main():
    global TIMEOUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--deploy", required=True, help="deployment configuration, as seen inside the frr container")
    ap.add_argument("--teardown", required=True, help="teardown configuration, as seen inside the frr container")
    ap.add_argument("--asn", required=True, type=int, help="default BGP instance ASN in the deployed configuration")
    ap.add_argument("--rounds", type=int, default=20)
    ap.add_argument("--load", type=int, default=0, help="busy loops to run during the rounds")
    ap.add_argument("--max-failures", type=int, default=3, help="stop once this many reloads have failed")
    ap.add_argument("--reload-timeout", type=int, default=TIMEOUT, help="seconds before a reload or probe times out")
    args = ap.parse_args()
    if args.rounds < 1 or args.load < 0 or args.max_failures < 1 or args.reload_timeout < 1:
        ap.error("--rounds, --max-failures and --reload-timeout must be at least 1, --load at least 0")
    TIMEOUT = args.reload_timeout

    version, major = frr_major()
    # An unreadable version is treated as a current one: better a refusal than a pass that never watched mgmtd.
    needed = BASELINE_NEEDS if major is None or major >= 9 else ("zebra", "bgpd")
    ident = container_identity()
    if ident is None:
        sys.exit("cannot identify the frr container with podman inspect")
    seen = pids()
    unprobed = [d for d in needed if seen[d] is None]
    absent = [d for d in needed if seen[d] == ""]
    if unprobed:
        sys.exit(f"cannot probe the PIDs of {', '.join(unprobed)} in the frr container (the probe failed)")
    if absent:
        sys.exit(f"no PID for {', '.join(absent)} in the frr container (not running)")
    baseline_error = config_error(args.asn, True)
    if baseline_error:
        sys.exit(f"invalid deployed baseline: {baseline_error}")
    known_logs = crashlog_paths()
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    busy = []
    failures = []
    reloads = 0
    applied = "deploy"  # the configuration the last reload left, None when it failed or was cut short
    restore = {"attempted": False}
    try:
        for _ in range(args.load):
            # Their own process group, so one kill stops each loop and its shell. Each is registered at once,
            # so a failure to start the next one still stops this one.
            busy.append(subprocess.Popen(["sh", "-c", "while :; do :; done"], start_new_session=True))
        for rnd in range(1, args.rounds + 1):
            for name, path in (("teardown", args.teardown), ("deploy", args.deploy)):
                applied = None
                res = frr(RELOAD, "--reload", "--overwrite", path)
                unapplied = None
                if res.returncode == 0:
                    unapplied = config_error(args.asn, name == "deploy")
                    if unapplied is None:
                        applied = name
                now_ident = container_identity()
                after = pids()
                reloads += 1
                # A daemon seen dead ("") was already recorded; its restart is not a second failure.
                # A failed probe (None) says nothing about the PID, so the last PID seen stays.
                changed = sorted(d for d in DAEMONS if seen[d] and after[d] is not None and seen[d] != after[d])
                unprobed = sorted(d for d in DAEMONS if after[d] is None)
                replaced = now_ident is not None and now_ident != ident
                if now_ident is None:
                    unprobed.append("container")
                seen = {d: seen[d] if after[d] is None else after[d] for d in DAEMONS}
                ident = now_ident if now_ident is not None else ident
                if res.returncode != 0 or unapplied or changed or unprobed or replaced:
                    logs = crashlog_paths()
                    failures.append({
                        "round": rnd,
                        "config": name,
                        "rc": res.returncode,
                        "config_error": unapplied,
                        "pid_changed": changed,
                        "probe_failed": unprobed,
                        "container_changed": replaced,
                        "output_tail": (res.stdout + res.stderr)[-2000:],
                        "crashlogs": crashlogs(logs - known_logs),
                    })
                    known_logs |= logs
                if len(failures) >= args.max_failures or STUCK:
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
        if applied != "deploy" and not STUCK:
            # Leave the appliance on its deployed configuration, whatever stopped the run.
            res = frr(RELOAD, "--reload", "--overwrite", args.deploy)
            unapplied = config_error(args.asn, True) if res.returncode == 0 else None
            restore = {"attempted": True, "ok": res.returncode == 0 and not STUCK and unapplied is None,
                       "config_error": unapplied,
                       "output_tail": (res.stdout + res.stderr)[-2000:]}
        elif STUCK:
            restore = {"attempted": False, "skipped": "a timed-out frr-reload.py is still running"}
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.SIG_DFL)

    # "stuck" covers a reload that timed out in the loop and one that timed out during the restoration.
    print(json.dumps({"frr": version, "reloads": reloads, "load": args.load, "failures": failures,
                      "restore": restore, "stuck": STUCK}, indent=1))
    return 1 if failures or restore.get("ok") is False else 0


if __name__ == "__main__":
    sys.exit(main())
