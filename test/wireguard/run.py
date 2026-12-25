#!/usr/bin/env python3
"""WireGuard restarts when its configuration changes, even if the run fails afterwards.

For the relay and appliance roles, run.py lifts the role's own tasks from the one that writes wg0.conf through the one
that enables wg-quick@wg0, plus the role's handlers when it has any, into a localhost play with the config path redirected
into a temp dir, and puts a failing task after them. A stub `systemctl` records its calls and tracks whether the unit is
active. A restart queued as a handler is dropped by that failure, so the stub never sees `restart`.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[2]
UNIT = "wg-quick@wg0"
STUB = """#!/bin/sh
echo "$*" >> "$D/calls"
case "$1" in
show) echo "LoadState=loaded"; echo "ActiveState=$(cat "$D/state")"; echo "UnitFileState=enabled" ;;
start | restart) echo active > "$D/state" ;;
stop) echo inactive > "$D/state" ;;
esac
"""
# Inputs for the two roles' templates, from the role's own variables.
RELAY = {"wg_server_private": "TEST_ONLY_KEY", "wg_client_public": "TEST_ONLY_KEY", "evpn_wireguard_tunnel_ip": "10.99.0.1/24",
         "_evpn_cloud_infra_onprem_peers": [{"ip": "10.99.0.2"}], "evpn_stretches": [{"subnet": "192.0.2.0/24"}]}
APPLIANCE = {"wg_client_private": "TEST_ONLY_KEY", "wg_server_public": "TEST_ONLY_KEY", "evpn_wireguard_tunnel_ip": "10.99.0.2/24",
             "_evpn_onprem_appliance_relays": [{"evpn_wireguard_endpoint_ip": "198.51.100.7", "evpn_wireguard_tunnel_ip": "10.99.0.1/24"}]}
ROLES = (("evpn_cloud_infra", RELAY), ("evpn_onprem_appliance", APPLIANCE))


def module_args(task, module):
    args = task.get(module)
    return args if isinstance(args, dict) else None


def lift(role, conf):
    """The role's tasks from the wg0.conf write through the enabling task, aimed at conf, and its handlers."""
    tasks = yaml.safe_load((ROOT / "ansible/roles" / role / "tasks/main.yml").read_text())
    start = next(i for i, t in enumerate(tasks)
                 if (a := module_args(t, "ansible.builtin.template")) and a["dest"] == "/etc/wireguard/wg0.conf")
    end = next(i for i, t in enumerate(tasks)
               if (a := module_args(t, "ansible.builtin.systemd")) and a["name"] == UNIT and a.get("enabled") is True)
    assert start < end, role
    lifted = copy.deepcopy(tasks[start:end + 1])
    template = lifted[0]["ansible.builtin.template"]
    template["src"] = str(ROOT / "ansible/roles" / role / "templates" / template["src"])
    template["dest"] = conf
    handlers_file = ROOT / "ansible/roles" / role / "handlers/main.yml"
    handlers = yaml.safe_load(handlers_file.read_text()) if handlers_file.exists() else []
    return lifted, handlers


def main():
    failed = 0
    with tempfile.TemporaryDirectory(prefix="ega-wg-restart-") as tmp:
        tmp = Path(tmp)
        Path(tmp, "systemctl").write_text(STUB)
        Path(tmp, "systemctl").chmod(0o755)
        collections = os.pathsep.join([os.path.expanduser("~/.ansible/collections"), "/usr/share/ansible/collections",
                                       os.environ.get("ANSIBLE_COLLECTIONS_PATH", "")])
        env = dict(os.environ, PATH=str(tmp) + os.pathsep + os.environ["PATH"], D=str(tmp), ANSIBLE_NOCOLOR="1",
                   ANSIBLE_HOME=str(tmp / "ansible"), ANSIBLE_COLLECTIONS_PATH=collections)
        for role, inputs in ROLES:
            (tmp / "state").write_text("active\n")  # wg0 is already up, on an older config
            conf = str(tmp / (role + "-wg0.conf"))
            tasks, handlers = lift(role, conf)

            def play(port, later_failure):
                """One run of the lifted tasks; returns (exit code, output, systemctl calls)."""
                (tmp / "calls").write_text("")
                body = tasks + ([{"name": "Later task", "ansible.builtin.fail": {"msg": "TEST_ONLY_LATER_FAILURE"}}]
                                if later_failure else [])
                play_file = tmp / "play.yml"
                play_file.write_text(json.dumps([{"hosts": "localhost", "connection": "local", "gather_facts": False,
                                                  "vars": dict(inputs, evpn_transport_type="wireguard", evpn_wireguard_port=port), "tasks": body,
                                                  "handlers": handlers}]))
                result = subprocess.run(["ansible-playbook", "-i", "localhost,", str(play_file)], env=env,
                                        capture_output=True, text=True)
                calls = (tmp / "calls").read_text().splitlines()
                return result.returncode, result.stdout + result.stderr, calls

            def check(name, ran, failure, restarts, starts=0):
                nonlocal failed
                rc, out, calls = ran
                got = sum(c.startswith("restart") and UNIT in c for c in calls)
                got_starts = sum(c.startswith("start ") and UNIT in c for c in calls)
                ok = ((rc != 0) == failure and (not failure or "TEST_ONLY_LATER_FAILURE" in out) and got == restarts
                      and got_starts == starts)
                print(("ok  " if ok else "FAIL") + " " + role + ": " + name)
                if not ok:
                    print("  want %d restarts and %s, got %d restarts, rc=%d, calls %s\n%s"
                          % (restarts, "a failed run" if failure else "success", got, rc, calls, out[-3000:]))
                    failed += 1

            check("a config differing from the running one, then a failing later task, still restarts wg0", play(51820, True), True, 1)
            check("the same config again does not restart wg0", play(51820, False), False, 0)
            check("a changed config with a failing later task still restarts wg0", play(51821, True), True, 1)
            check("the same config again does not restart wg0 after the failed run", play(51821, False), False, 0)
            check("a changed config restarts wg0 once when the run succeeds", play(51822, False), False, 1)
            (tmp / "state").write_text("inactive\n")  # wg0 went down; its config did not change
            check("an unchanged config starts wg0 when it is down", play(51822, False), False, 0, starts=1)
    print("%d cases failed" % failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
