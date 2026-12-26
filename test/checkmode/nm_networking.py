#!/usr/bin/env python3
"""The on-prem network reconcile under `ansible-playbook --check` reads the host and changes nothing.

run.py plays the role's real nm_networking.yml in check mode against stub nmstatectl and nmcli commands that log each call.
The reads must run (their output feeds later tasks), and neither the apply nor a profile delete may.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
STATE = """interfaces:
  - name: eth9
    type: ethernet
    profile-name: ega-trunk-eth9
  - name: eth7
    type: ethernet
    profile-name: ega-trunk-eth7
"""
NMSTATECTL = '#!/bin/sh\necho "nmstatectl $*" >> "$CALLS"\n[ "$1" = show ] && cat "$STATE_FILE"\nexit 0\n'
# A saved profile of a trunk whose NIC is gone, which `nmstatectl show` cannot see.
NMCLI = '#!/bin/sh\necho "nmcli $*" >> "$CALLS"\n[ "$4" = UUID,NAME ] && echo "11111111-2222-3333-4444-555555555555:ega-trunk-eth5"\nexit 0\n'
PLAY = """- hosts: localhost
  connection: local
  gather_facts: false
  vars:
    evpn_transport_type: wireguard
    evpn_trunk_interface: eth9
    evpn_bgp_ip: 10.99.0.2
    evpn_stretches: [{vlan: 100, name: production, subnet: 10.42.1.0/24, onprem_gateway: 10.42.1.1}]
  tasks:
    - name: Reconcile the network
      ansible.builtin.include_role:
        name: evpn_onprem_appliance
        tasks_from: nm_networking
"""


def main():
    with tempfile.TemporaryDirectory(prefix="ega-check-nm-") as tmp:
        tmp = Path(tmp)
        for name, body in (("nmstatectl", NMSTATECTL), ("nmcli", NMCLI)):
            (tmp / name).write_text(body)
            (tmp / name).chmod(0o755)
        (tmp / "state").write_text(STATE)
        (tmp / "calls").write_text("")
        (tmp / "play.yml").write_text(PLAY)
        env = dict(os.environ, PATH=str(tmp) + os.pathsep + os.environ["PATH"], CALLS=str(tmp / "calls"),
                   STATE_FILE=str(tmp / "state"), ANSIBLE_NOCOLOR="1", ANSIBLE_HOME=str(tmp / "ansible"),
                   ANSIBLE_ROLES_PATH=str(ROOT / "ansible/roles"))
        result = subprocess.run(["ansible-playbook", "--check", "-i", "localhost,", str(tmp / "play.yml")],
                                env=env, capture_output=True, text=True)
        output = result.stdout + result.stderr
        calls = (tmp / "calls").read_text().splitlines()
        wrote = [c for c in calls if " apply" in c or " delete" in c]
        read_saved = "nmcli --escape no --get-values UUID,NAME connection show" in calls
        ok = result.returncode == 0 and "nmstatectl show" in calls and read_saved and not wrote
        print(("ok  " if ok else "FAIL") + " the network reconcile under --check reads the host and changes nothing")
        if not ok:
            print("rc=%d, calls %s, writes %s\n%s" % (result.returncode, calls, wrote, output[-3000:]))
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
