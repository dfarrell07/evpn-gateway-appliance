#!/usr/bin/env python3
"""Removing a transport, at teardown or when a host switches to another one: a real failure must stop the run, and an
absent or stopped service must not. run.py plays the appliance's ipsec_absent.yml and the WireGuard teardown, which the
relay and the appliance run on a switch as well, once per case. The `ipsec`, `ip` and `systemctl` symlinks it creates run this file as those commands, answering from the
case's FAKE_ANSWERS and logging each call.

Each case runs a temporary copy of the roles with /etc and /run/pluto moved under its directory.
"""

import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import yaml

HERE = Path(__file__).resolve().parent
ROLES = HERE.parents[1] / "ansible" / "roles"
APPLIANCE, RELAY = "evpn_onprem_appliance", "evpn_cloud_infra"
SOCKET = "run/pluto/pluto.ctl"
WGCONF = "etc/wireguard/wg0.conf"
FILES = ["etc/ipsec.d/ega-aws-link", "etc/ipsec.d/ega-aws.applied", "etc/ipsec.d/ega-aws.conf", "etc/ipsec.d/ega-aws.secrets",
         "etc/systemd/system/ipsec.service.d/ega-aws.conf"]
UNAPPLIED = [f for f in FILES if not f.endswith(".applied")]
LOADED = '"ega-aws-1": 10.0.0.2...203.0.113.1\n"ega-aws-2": 10.0.0.2...203.0.113.2\n"office": 10.0.0.2...198.51.100.9\n'
HANG = "hang"
# Libreswan 5's own errors: a socket left by a crashed pluto, a pluto that stopped, and a request that failed.
REFUSED = [30, "", "connect(pluto_ctl) failed: Connection refused (errno 111)"]
STOPPED = [30, "", 'Pluto is not running (no "/run/pluto/pluto.ctl"): No such file or directory (errno 2)']
BROKEN = [30, "", "write(pluto_ctl) failed: Broken pipe (errno 32)"]
READ, REMOVE, REREAD = ("Read loaded IPsec connections", "Remove appliance IPsec kernel leftovers",
                        "Reread Libreswan secrets after removing appliance keys")
UNLOAD = "Stop and unload appliance IPsec connections"
WG_OFF = "Stop and disable the WireGuard tunnel"
DELETES = ["ipsec delete ega-aws-1", "ipsec delete ega-aws-2"]
WG_STOPS = ["systemctl disable wg-quick@wg0", "systemctl stop wg-quick@wg0"]


def ipsec(name, want=None, left=(), calls=(), present=(SOCKET, *FILES), **answers):
    """A case of ipsec_absent.yml: want is the task that must fail, left the files that must remain, and calls the
    connection deletes that must run. Answers replace those of the ipsec commands they name; state's is `ip xfrm state`'s."""
    replies = {"ipsec connectionstatus": [0, LOADED, ""], "ipsec rereadsecrets": [0, "", ""]}
    replies.update({"ipsec " + k: v for k, v in answers.items() if k != "state"})
    if "state" in answers:
        replies["ip xfrm state"] = answers["state"]
    return dict(name="IPsec: " + name, role=APPLIANCE, tasks="ipsec_absent", want=want, left=list(left), calls=list(calls),
                present=present, answers=replies)


def wireguard(name, want=None, left=(), calls=(), present=(WGCONF,), **answers):
    """A case of the WireGuard teardown: the private key's file must go unless the tunnel could not be stopped."""
    replies = {"systemctl show wg-quick@wg0": [0, "LoadState=loaded\nActiveState=active\nUnitFileState=enabled\n", ""],
               "systemctl is-enabled wg-quick@wg0 -l": [0, "enabled\n", ""]}
    replies.update({"systemctl %s wg-quick@wg0" % k: v for k, v in answers.items()})
    return dict(name="WireGuard: " + name, role=RELAY, tasks="wireguard_teardown", want=want, left=list(left),
                calls=list(calls), present=present, answers=replies)


CASES = [
    ipsec("both tunnels loaded", calls=DELETES),
    ipsec("never configured", present=()),
    ipsec("pluto crashed and left its socket", connectionstatus=REFUSED, rereadsecrets=REFUSED),
    ipsec("pluto stops during the removal", calls=DELETES, rereadsecrets=STOPPED),
    # The connections may still be loaded, so nothing may be removed or reported as done.
    ipsec("unreadable connections", READ, FILES, connectionstatus=BROKEN),
    ipsec("pluto hangs", READ, FILES, connectionstatus=HANG),
    # ega-aws.conf must survive: without it, a rerun would take the leftovers for another connection's.
    ipsec("unreadable kernel states", REMOVE, UNAPPLIED, DELETES, state=[2, "", "RTNETLINK answers: Operation not permitted"]),
    # Pluto still holds the keys whose file is gone.
    ipsec("pluto keeps the secrets", REREAD, calls=DELETES, rereadsecrets=BROKEN),
    # The connection stays loaded with its key.
    ipsec("pluto refuses a delete", UNLOAD, UNAPPLIED, DELETES, **{"delete ega-aws-1": BROKEN}),
    wireguard("tunnel up", calls=WG_STOPS),
    wireguard("not installed, key left behind", **{"show": [0, "LoadState=not-found\nActiveState=inactive\n", ""], "is-enabled": [1, "not-found\n", ""]}),
    # A tunnel left up keeps its routes, which shadow the new transport's, and its key.
    wireguard("stop fails", WG_OFF, [WGCONF], WG_STOPS, stop=[1, "", "Failed to stop unit: Connection timed out"]),
]


def fake(name, args):
    """Log the call and give the case's answer, or else succeed silently."""
    line = " ".join([name, *args])
    with open(os.environ["FAKE_LOG"], "a") as log:
        log.write(line + "\n")
    answer = json.loads(os.environ["FAKE_ANSWERS"]).get(line, [0, "", ""])
    if answer == HANG:
        time.sleep(30)
        return 0
    rc, out, err = answer
    print(out, end="")
    print(err, file=sys.stderr)
    return rc


def copy_roles(tmp, hang):
    """Copy what the cases play of both roles, with the host paths under tmp."""
    (tmp / "roles" / RELAY / "tasks").mkdir(parents=True)
    text = (ROLES / RELAY / "tasks" / "wireguard_teardown.yml").read_text().replace("/etc/wireguard", str(tmp) + "/etc/wireguard")
    (tmp / "roles" / RELAY / "tasks" / "wireguard_teardown.yml").write_text(text)
    (tmp / "roles" / APPLIANCE / "tasks").mkdir(parents=True)
    (tmp / "roles" / APPLIANCE / "files").mkdir()
    for path in ("tasks/ipsec_absent.yml", "files/ega_aws_tunnels.py"):
        text = (ROLES / APPLIANCE / path).read_text()
        for old in ("/etc/ipsec.d", "/etc/systemd", "/run/pluto"):
            text = text.replace(old, str(tmp) + old)
        text = text.replace("/usr/bin/python3", sys.executable)
        (tmp / "roles" / APPLIANCE / path).write_text(text.replace("timeout: 60", "timeout: 5") if hang else text)


def play(case):
    """Run the case in its own directory; return what went wrong."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        copy_roles(tmp, HANG in case["answers"].values())
        (tmp / "bin").mkdir()
        for name in ("ipsec", "ip", "systemctl"):
            (tmp / "bin" / name).symlink_to(HERE / "run.py")
        for path in (SOCKET, *FILES, WGCONF):
            (tmp / path).parent.mkdir(parents=True, exist_ok=True)
        for path in case["present"]:
            (tmp / path).touch()
        log = tmp / "calls"
        log.touch()
        env = dict(os.environ, PATH=str(tmp / "bin") + os.pathsep + os.environ["PATH"], ANSIBLE_NOCOLOR="1",
                   ANSIBLE_STDOUT_CALLBACK="default", ANSIBLE_ROLES_PATH=str(tmp / "roles"), ANSIBLE_HOME=str(tmp / "home"),
                   ANSIBLE_REMOTE_TEMP=str(tmp / "home" / "tmp"), FAKE_LOG=str(log), FAKE_ANSWERS=json.dumps(case["answers"]))
        extra = {"role": case["role"], "tasks": case["tasks"], "evpn_transport_type": "direct-connect",
                 "ansible_python_interpreter": sys.executable}
        p = subprocess.run(["ansible-playbook", "-i", "localhost,", str(HERE / "play.yml"), "-e", json.dumps(extra)],
                           env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        left = [f for f in (*FILES, WGCONF) if (tmp / f).exists()]
        calls = [c for c in log.read_text().splitlines() if c.startswith(("ipsec delete ", *WG_STOPS))]
    failed = p.stdout.split("\nfatal: ", 1)[0].rsplit("\nTASK [", 1)[-1].split("]", 1)[0] if p.returncode else ""
    want = "%s : %s" % (case["role"], case["want"]) if case["want"] else ""
    wrong = ["%s: got %s, want %s" % (what, got or "none", expected or "none") for what, got, expected in (
        ("failed task", failed, want), ("files left", left, case["left"]), ("calls", calls, case["calls"])) if got != expected]
    return wrong + [(p.stdout + p.stderr)[-3000:]] if wrong else []


def main():
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        results = list(pool.map(play, CASES))
    for case, wrong in zip(CASES, results):
        print("\n  ".join(["%s %s" % ("FAIL" if wrong else "ok  ", case["name"]), *wrong]))
    failed = sum(map(bool, results))
    print("%d of %d cases failed" % (failed, len(CASES)))
    return 1 if failed else 0


if __name__ == "__main__":
    NAME = os.path.basename(sys.argv[0])
    sys.exit(main() if NAME == "run.py" else fake(NAME, sys.argv[1:]))
