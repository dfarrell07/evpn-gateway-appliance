#!/usr/bin/env python3
"""The WireGuard key tasks under `ansible-playbook --check` on a controller with and without saved keys.

run.py plays the real wireguard_keys.yml from a temp playbook directory, with a stub `wg` that fails if it runs. Without a
keys file, check mode must succeed, leave no key directory and give the configs placeholder keys; with one, it must
load the saved keys. A real run with a key-printing `wg` stub must generate, save and use real keys, never placeholders.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
WG = '#!/bin/sh\necho "wg $*" >> "$CALLS"\nexit 1\n'
# For the real run: genkey prints a fresh key, pubkey derives one from stdin.
WG_REAL = '#!/bin/sh\necho "wg $*" >> "$CALLS"\n[ "$1" = genkey ] && echo "GEN$(wc -l < "$CALLS")" && exit 0\n' \
          '[ "$1" = pubkey ] && echo "PUB$(cat)" && exit 0\nexit 1\n'
KEYS = 'wg_server_private: "SAVED_SERVER_PRIVATE"\nwg_server_public: "SAVED_SERVER_PUBLIC"\n' \
       'wg_client_private: "SAVED_CLIENT_PRIVATE"\nwg_client_public: "SAVED_CLIENT_PUBLIC"\n'
PLAY = """- hosts: localhost
  connection: local
  gather_facts: false
  tasks:
    - name: Load the keys
      ansible.builtin.include_role:
        name: evpn_cloud_infra
        tasks_from: wireguard_keys
    - name: Show which keys the configs would get
      ansible.builtin.assert:
        that:
          - wg_server_private == want_private
          - wg_client_public == want_public
"""


def main():
    failed = 0
    for name, saved, want, want_public, check in (
            ("without saved keys", False, "CHECK_MODE_PLACEHOLDER", "CHECK_MODE_PLACEHOLDER", True),
            ("with saved keys", True, "SAVED_SERVER_PRIVATE", "SAVED_CLIENT_PUBLIC", True),
            ("real run without saved keys", False, "GEN1", "PUBGEN3", False)):
        with tempfile.TemporaryDirectory(prefix="ega-check-wg-") as tmp:
            tmp = Path(tmp)
            (tmp / "bin").mkdir()
            (tmp / "play").mkdir()
            (tmp / "bin/wg").write_text(WG if check else WG_REAL)
            (tmp / "bin/wg").chmod(0o755)
            (tmp / "calls").write_text("")
            (tmp / "play/play.yml").write_text(PLAY)
            if saved:
                (tmp / ".wg-keys").mkdir()
                (tmp / ".wg-keys/keys.yml").write_text(KEYS)
            env = dict(os.environ, PATH=str(tmp / "bin") + os.pathsep + os.environ["PATH"], CALLS=str(tmp / "calls"),
                       ANSIBLE_NOCOLOR="1", ANSIBLE_HOME=str(tmp / "ansible"), ANSIBLE_ROLES_PATH=str(ROOT / "ansible/roles"))
            result = subprocess.run(["ansible-playbook"] + (["--check"] if check else []) + ["-i", "localhost,", "-e", "want_private=" + want, "-e", "want_public=" + want_public,
                                     str(tmp / "play/play.yml")], env=env, capture_output=True, text=True)
            calls = (tmp / "calls").read_text().splitlines()
            if check:
                ok = result.returncode == 0 and not calls and (saved or not (tmp / ".wg-keys").exists())
            else:
                keys = tmp / ".wg-keys/keys.yml"
                ok = result.returncode == 0 and keys.exists() and "PLACEHOLDER" not in keys.read_text()
            what = " check mode %s gives %s and changes nothing" if check else " %s saves and uses %s"
            print(("ok  " if ok else "FAIL") + what % (name, want))
            if not ok:
                print("rc=%d, wg calls %s\n%s" % (result.returncode, calls, (result.stdout + result.stderr)[-3000:]))
                failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
