#!/usr/bin/env python3
"""Role tasks under `ansible-playbook --check`, against stub commands that log each call.

The on-prem network reconcile must run its reads (their output feeds later tasks) and neither the apply nor a profile
delete. Without a WireGuard keys file, check mode must succeed, leave no key directory and give the configs placeholder
keys; with one, it must load the saved keys. A real run must generate, save and use real keys, never placeholders.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
LOG = '#!/bin/sh\necho "%s $*" >> "$CALLS"\n'
STATE = """interfaces:
  - name: eth9
    type: ethernet
    profile-name: ega-trunk-eth9
"""
STUBS_NM = {"nmstatectl": LOG % "nmstatectl" + '[ "$1" = show ] && cat "$STATE_FILE"\nexit 0\n',
            # A saved profile of a trunk whose NIC is gone, which `nmstatectl show` cannot see.
            "nmcli": LOG % "nmcli" + '[ "$4" = UUID,NAME ] && echo "11111111-2222-3333-4444-555555555555:ega-trunk-eth5"\n'
                     'exit 0\n'}
# For the real run: genkey prints a fresh key, pubkey derives one from stdin.
WG_REAL = LOG % "wg" + '[ "$1" = genkey ] && echo "GEN$(wc -l < "$CALLS")" && exit 0\n[ "$1" = pubkey ] && echo "PUB$(cat)" && exit 0\nexit 1\n'
KEYS = 'wg_server_private: "SAVED_SERVER_PRIVATE"\nwg_server_public: "SAVED_SERVER_PUBLIC"\n' \
       'wg_client_private: "SAVED_CLIENT_PRIVATE"\nwg_client_public: "SAVED_CLIENT_PUBLIC"\n'
NM_VARS = """    evpn_transport_type: wireguard
    evpn_trunk_interface: eth9
    evpn_bgp_ip: 10.99.0.2
    evpn_stretches: [{vlan: 100, name: production, subnet: 10.42.1.0/24, onprem_gateway: 10.42.1.1}]
"""
WG_ASSERT = """    - name: Show which keys the configs would get
      ansible.builtin.assert:
        that:
          - wg_server_private == want_private
          - wg_client_public == want_public
"""


def play(tmp, role, tasks_from, stubs, check=True, play_vars="", after="", extra=()):
    """Play one role task file from tmp/play with the stubs first on PATH; return (rc, calls, output)."""
    (tmp / "bin").mkdir()
    (tmp / "play").mkdir()
    for name, body in stubs.items():
        (tmp / "bin" / name).write_text(body)
        (tmp / "bin" / name).chmod(0o755)
    (tmp / "calls").write_text("")
    (tmp / "play/play.yml").write_text(
        "- hosts: localhost\n  connection: local\n  gather_facts: false\n" + ("  vars:\n" + play_vars if play_vars else "") +
        "  tasks:\n    - name: Run the tasks\n      ansible.builtin.include_role:\n        name: %s\n        tasks_from: %s\n"
        % (role, tasks_from) + after)
    env = dict(os.environ, PATH=str(tmp / "bin") + os.pathsep + os.environ["PATH"], CALLS=str(tmp / "calls"),
               STATE_FILE=str(tmp / "state"), ANSIBLE_NOCOLOR="1", ANSIBLE_HOME=str(tmp / "ansible"),
               ANSIBLE_ROLES_PATH=str(ROOT / "ansible/roles"))
    result = subprocess.run(["ansible-playbook"] + (["--check"] if check else []) + ["-i", "localhost,", *extra,
                            str(tmp / "play/play.yml")], env=env, capture_output=True, text=True)
    return result.returncode, (tmp / "calls").read_text().splitlines(), result.stdout + result.stderr


def nm_networking(tmp):
    (tmp / "state").write_text(STATE)
    rc, calls, out = play(tmp, "evpn_onprem_appliance", "nm_networking", STUBS_NM, play_vars=NM_VARS)
    wrote = [c for c in calls if " apply" in c or " delete" in c]
    read_saved = "nmcli --escape no --get-values UUID,NAME connection show" in calls
    ok = rc == 0 and "nmstatectl show" in calls and read_saved and not wrote
    return ok, "the network reconcile under --check reads the host and changes nothing", (rc, calls, out)


def wireguard_keys(saved, want, want_public, check):
    def case(tmp):
        if saved:
            (tmp / ".wg-keys").mkdir()
            (tmp / ".wg-keys/keys.yml").write_text(KEYS)
        rc, calls, out = play(tmp, "evpn_cloud_infra", "wireguard_keys",
                              {"wg": LOG % "wg" + "exit 1\n" if check else WG_REAL}, check=check, after=WG_ASSERT,
                              extra=("-e", "want_private=" + want, "-e", "want_public=" + want_public))
        keys = tmp / ".wg-keys/keys.yml"
        if check:
            ok = rc == 0 and not calls and (saved or not (tmp / ".wg-keys").exists())
        else:
            ok = rc == 0 and keys.exists() and "PLACEHOLDER" not in keys.read_text()
        what = "WireGuard keys: check mode %s gives %s and changes nothing" if check else "WireGuard keys: %s saves and uses %s"
        return ok, what % ("with saved keys" if saved else "without saved keys" if check else "a real run without saved keys",
                           want), (rc, calls, out)
    return case


CASES = [nm_networking,
         wireguard_keys(False, "CHECK_MODE_PLACEHOLDER", "CHECK_MODE_PLACEHOLDER", True),
         wireguard_keys(True, "SAVED_SERVER_PRIVATE", "SAVED_CLIENT_PUBLIC", True),
         wireguard_keys(False, "GEN1", "PUBGEN3", False)]


def main():
    failed = 0
    for case in CASES:
        with tempfile.TemporaryDirectory(prefix="ega-check-") as tmp:
            ok, name, (rc, calls, out) = case(Path(tmp))
        print(("ok  " if ok else "FAIL") + " " + name)
        if not ok:
            print("rc=%d, calls %s\n%s" % (rc, calls, out[-3000:]))
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
