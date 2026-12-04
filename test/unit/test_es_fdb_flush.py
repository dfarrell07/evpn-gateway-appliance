"""Exercise ES attachment and stale-MAC gating with a bounded shell caller."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


HELPER = (Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance"
          / "files/ega-es-fdb-flush.sh")
PORT = "trunk-bond1"
LOCAL = {"accessPort": PORT, "flags": ["local", "nonDF"]}
MAC = {"type": "local", "intf": PORT}
ESI = "03:02:65:67:61:00:01:00:00:01"
MARKER = r"^ES_FDB_FLUSHED( [0-9a-f]{2}(:[0-9a-f]{2}){5})+\n$"


def mac_table(*vnis):
    # FRR's all-VNI detail JSON: VNI -> {numMacs, macs: {MAC: entry}}.
    return {str(10010 + i): {"numMacs": len(entries), "macs": {
        f"02:00:00:00:00:{j:02x}": entry for j, entry in enumerate(entries)
    }} for i, entries in enumerate(vnis)}


class EsFdbFlush(unittest.TestCase):
    def run_helper(self, replies, macs=None, bridge_rc=0, macs_rc=0, bound=30):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "replies").write_text("\n".join(replies) + "\n")
            (root / "macs").write_text(json.dumps(macs if macs is not None else {}))
            for name in ("podman", "bridge", "sleep"):
                stub = root / name
                stub.write_text('''#!/bin/sh
printf '%s %s\\n' "${0##*/}" "$*" >> "$FIXTURE/calls"
case "${0##*/}" in
podman)
    case "$*" in
    *"show evpn es json") head -n 1 "$FIXTURE/replies"; sed -i '1d' "$FIXTURE/replies" ;;
    *"show evpn mac vni all detail json") cat "$FIXTURE/macs"; exit "$MACS_RC" ;;
    *) exit 2 ;;
    esac ;;
bridge) exit "$BRIDGE_RC" ;;
esac
''')
                stub.chmod(0o755)
            result = subprocess.run(
                # A generous bound keeps loaded CI from timing out; the no-ES case passes 1 s.
                ["timeout", "-k", "1s", f"{bound}s", "sh", str(HELPER), PORT],
                env=dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                         FIXTURE=str(root), BRIDGE_RC=str(bridge_rc), MACS_RC=str(macs_rc)),
                capture_output=True, text=True, timeout=bound + 5,
            )
            calls = (root / "calls").read_text().splitlines() if (root / "calls").exists() else []
            return result, calls

    def test_waits_for_correct_local_non_bypass_es_then_flushes_once(self):
        rejected = [[], [dict(LOCAL, accessPort="other")], [dict(LOCAL, flags=["remote"])],
                    [dict(LOCAL, flags=["local", "bypass"])], {"unexpected": []}, [None],
                    [dict(LOCAL, flags="local")]]
        replies = ["invalid JSON"] + [json.dumps(es) for es in rejected] + [json.dumps([LOCAL])]
        result, calls = self.run_helper(replies, mac_table([MAC]))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, MARKER)
        self.assertEqual(calls.count("sleep 1"), len(replies) - 1)
        self.assertEqual(calls.count("podman exec frr vtysh -d zebra -c show evpn es json"), len(replies))
        self.assertEqual(calls.count("podman exec frr vtysh -d zebra -c show evpn mac vni all detail json"), 1)
        self.assertEqual(calls[-1], f"bridge fdb flush dev trunk-br brport {PORT} nopermanent")
        self.assertEqual(sum(c.startswith("bridge ") for c in calls), 1)

    def test_attached_es_with_no_stale_local_macs_does_not_flush(self):
        for table in ({}, {"10010": {"numMacs": 0}},
                      mac_table([dict(MAC, esi=ESI)], [dict(MAC, esi=ESI)])):
            with self.subTest(table=table):
                result, calls = self.run_helper([json.dumps([LOCAL])], table)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(any(c.startswith("bridge ") for c in calls))

    def test_one_local_mac_without_esi_in_any_vni_flushes_once(self):
        for stale in (MAC, dict(MAC, esi="00:00:00:00:00:00:00:00:00:00")):
            with self.subTest(stale=stale):
                table = mac_table([dict(MAC, esi=ESI)], [dict(MAC, esi=ESI), stale])
                result, calls = self.run_helper([json.dumps([LOCAL])], table)
                self.assertEqual(result.returncode, 0, result.stderr)
                # Only the stale MAC is named; MACs that carry the ESI are not.
                self.assertEqual(result.stdout, "ES_FDB_FLUSHED 02:00:00:00:00:01\n")
                self.assertEqual(sum(c.startswith("bridge ") for c in calls), 1)

    def test_numMacs_nested_in_macs_does_not_hide_a_stale_mac(self):
        # FRR 10.7 can print numMacs inside "macs" (fixed on master by 5e95e2dba019).
        table = {"10010": {"macs": {"numMacs": 51, "02:00:00:00:00:01": MAC}},
                 "10011": 7}
        result, calls = self.run_helper([json.dumps([LOCAL])], table)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "ES_FDB_FLUSHED 02:00:00:00:00:01\n")
        self.assertEqual(sum(c.startswith("bridge ") for c in calls), 1)

    def test_macs_on_other_interfaces_and_nonlocal_macs_are_ignored(self):
        table = mac_table([dict(MAC, intf="other"), dict(MAC, type="remote"),
                           dict(MAC, type="auto"), dict(MAC, esi=ESI)])
        result, calls = self.run_helper([json.dumps([LOCAL])], table)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertFalse(any(c.startswith("bridge ") for c in calls))

    def test_bypass_does_not_flush(self):
        result, calls = self.run_helper(
            [json.dumps([dict(LOCAL, flags=["local", "bypass"])])], mac_table([MAC]))
        self.assertEqual(result.returncode, 124, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertFalse(any("show evpn mac" in c or c.startswith("bridge ") for c in calls))

    def test_failed_or_malformed_mac_query_does_not_flush(self):
        for table, rc in ((mac_table([MAC]), 7), ([], 0)):
            with self.subTest(table=table, rc=rc):
                result, calls = self.run_helper([json.dumps([LOCAL])], table, macs_rc=rc)
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(any(c.startswith("bridge ") for c in calls))

    def test_no_es_is_bounded_and_flush_failure_is_returned(self):
        result, calls = self.run_helper(["[]"], bound=1)
        self.assertEqual(result.returncode, 124, result.stderr)
        self.assertFalse(any(c.startswith("bridge ") for c in calls))
        result, _ = self.run_helper([json.dumps([LOCAL])], mac_table([MAC]), bridge_rc=7)
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(result.stdout, "")
