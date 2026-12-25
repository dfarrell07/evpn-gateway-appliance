"""Check when the ES FDB flush helper flushes, with podman, bridge and sleep stubbed."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HELPER = (Path(__file__).resolve().parents[2]
          / "ansible/roles/evpn_onprem_appliance/files/ega-es-fdb-flush.sh")
PORT = "trunk-bond1"
ES = json.dumps([{"accessPort": PORT, "flags": ["local"]}])
MAC = {"type": "local", "intf": PORT}
ESI = "03:02:65:67:61:00:01:00:00:01"
STUB = """#!/bin/sh
echo "${0##*/} $*" >> "$D/calls"
case "$*" in
*"evpn es json") head -n 1 "$D/es"; sed -i 1d "$D/es" ;;
*"detail json") cat "$D/macs"; exit "$MACS_RC" ;;
"fdb flush"*) exit "$FLUSH_RC" ;;
esac
"""


def run(es, macs, macs_rc=0, flush_rc=0):
    with tempfile.TemporaryDirectory() as d:
        Path(d, "es").write_text("\n".join(es) + "\n")
        Path(d, "macs").write_text(json.dumps(macs))
        for name in ("podman", "bridge", "sleep"):
            Path(d, name).write_text(STUB)
            Path(d, name).chmod(0o755)
        env = dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d, MACS_RC=str(macs_rc),
                   FLUSH_RC=str(flush_rc))
        result = subprocess.run(["timeout", "30s", "sh", str(HELPER), PORT],
                                capture_output=True, text=True, env=env, check=False)
        assert result.returncode == (macs_rc or flush_rc), (result.returncode, result.stderr)
        return result.stdout, Path(d, "calls").read_text().splitlines()


class EsFdbFlush(unittest.TestCase):
    def test_waits_for_the_local_es_then_flushes_once_for_a_stale_mac(self):
        # FRR 10.7 can nest numMacs inside "macs".
        bypass = json.dumps([{"accessPort": PORT, "flags": ["local", "bypass"]}])
        other = json.dumps([{"accessPort": "other", "flags": ["local"]}, {"accessPort": PORT, "flags": ["remote"]}])
        macs = {"10010": {"macs": {"numMacs": 2, "02:00:00:00:00:01": MAC,
                                   "02:00:00:00:00:02": dict(MAC, esi=ESI)}}}
        stdout, calls = run(["[]", other, bypass, ES], macs)
        self.assertEqual(stdout, "ES_FDB_FLUSHED 02:00:00:00:00:01\n")
        self.assertEqual(calls.count("sleep 1"), 3)
        self.assertEqual([c for c in calls if c.startswith("bridge ")],
                         [f"bridge fdb flush dev trunk-br brport {PORT} nopermanent"])

    def test_does_not_flush_healthy_macs_or_after_a_failed_read(self):
        healthy = {"10010": {"macs": {"02:00:00:00:00:01": dict(MAC, esi=ESI),
                                      "02:00:00:00:00:02": dict(MAC, intf="other"),
                                      "02:00:00:00:00:03": dict(MAC, type="remote")}},
                   "10011": {"numMacs": 0}}
        stale = {"10010": {"macs": {"02:00:00:00:00:01": MAC}}}
        for macs, rc in ((healthy, 0), (stale, 7)):
            with self.subTest(rc=rc):
                stdout, calls = run([ES], macs, rc)
                self.assertEqual(stdout, "")
                self.assertFalse(any(c.startswith("bridge ") for c in calls))

    def test_failed_flush_is_not_reported_as_flushed(self):
        stdout, calls = run([ES], {"10010": {"macs": {"02:00:00:00:00:01": MAC}}}, flush_rc=7)
        self.assertEqual(stdout, "")
        self.assertTrue(calls[-1].startswith("bridge fdb flush "))
