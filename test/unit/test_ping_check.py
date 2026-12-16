"""Check that the ping helper fails on loss, duplicates and empty samples, with ping stubbed."""

import ctypes
import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HELPER = Path(__file__).resolve().parents[2] / "test/ansible/playbooks/files/ping_check.py"
SPEC = importlib.util.spec_from_file_location("ping_check", HELPER)
ping_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ping_check)

IPUTILS = ("PING 10.42.1.10 (10.42.1.10) from 10.42.1.2 br-vni10100: 56(84) bytes of data.\n"
           "64 bytes from 10.42.1.10: icmp_seq=1 ttl=64 time=0.351 ms\n\n"
           "--- 10.42.1.10 ping statistics ---\n"
           "{summary}\nrtt min/avg/max/mdev = 0.281/0.330/0.351/0.026 ms\n")
# Continuous ping stubbed as the sampler runs it, including outstanding notices for $DROP.
STUB = """#!/usr/bin/env python3
import os, signal, time
drop, dup = (set(map(int, os.environ.get(name, "").split())) for name in ("DROP", "DUP"))
sent = 0
stopped = False
def stop(*_):
    global stopped
    stopped = True
signal.signal(signal.SIGINT, stop)
while not stopped:
    if sent in drop:
        print(f"[{time.time():.6f}] no answer yet for icmp_seq={sent}", flush=True)
    sent += 1
    for copy in range(1 + (sent in dup)) if sent not in drop else ():
        line = f"[{time.time():.6f}] 64 bytes from 10.42.1.10: icmp_seq={sent} ttl=64 time=0.2 ms"
        print(line + (" (DUP!)" if copy else ""), flush=True)
    time.sleep(0.02)
print(f"\\n--- ping statistics ---\\n{sent} packets transmitted, {sent - len(drop & set(range(1, sent + 1)))} received")
"""
# A ping that answers every echo, and records each call's -c count next to itself.
BATCH_STUB = """#!/usr/bin/env python3
import os, sys
count = int(sys.argv[sys.argv.index("-c") + 1])
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "calls"), "a") as calls:
    calls.write(f"{count}\\n")
print("PING 10.42.1.5 (10.42.1.5) 56(84) bytes of data.")
for seq in range(1, count + 1):
    print(f"64 bytes from 10.42.1.5: icmp_seq={seq} ttl=64 time=0.2 ms")
print(f"\\n--- 10.42.1.5 ping statistics ---\\n{count} packets transmitted, {count} received, 0% packet loss, time 4005ms")
"""


def replies(*seqs, time_ms=0.2):
    return [f"64 bytes from 10.42.1.10: icmp_seq={seq} ttl=64 time={time_ms} ms" for seq in seqs]








def die_with_parent():
    """A runner that is killed mid-test never reaches its cleanup, and its sampler would loop for ever."""
    if sys.platform == "linux":
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        Path(self.tmp.name, "ping").write_text(STUB)
        Path(self.tmp.name, "ping").chmod(0o755)
        self.env = dict(os.environ, PATH=self.tmp.name + os.pathsep + os.environ["PATH"])

    def run_sample(self, bound, grace=(), marker=None, strict_start=False, **env):
        directory = Path(self.tmp.name, "sample")
        directory.mkdir()
        if marker is not None:
            Path(directory, "recovered").write_text(marker)
        proc = subprocess.Popen([sys.executable, HELPER, "--sample", directory, "--bound", bound, *grace, *(["--strict-start"] if strict_start else []), "-I",
                                 "edge-br.100", "10.42.1.5"], env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, start_new_session=True, preexec_fn=die_with_parent)
        try:
            deadline = time.monotonic() + 30
            log = Path(directory, "log")
            while not log.exists() or "icmp_seq=12 " not in log.read_text():
                self.assertIsNone(proc.poll(), "the sampler exited before logging the expected reply")
                self.assertLess(time.monotonic(), deadline, "the sampler never logged a reply")
                time.sleep(0.05)
            Path(directory, "run").unlink()
            output = proc.communicate(timeout=30)[0]
            return proc.returncode, output
        finally:
            if proc.returncode is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.communicate()
            proc.stdout.close()

    def test_the_default_sends_a_warm_up_probe_first(self):
        Path(self.tmp.name, "ping").write_text(BATCH_STUB)
        proc = subprocess.run([sys.executable, HELPER, "-t", "1", "10.42.1.5"], env=self.env,
                              capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(Path(self.tmp.name, "calls").read_text().split(), ["2", "5"])

    def test_a_complete_summary_does_not_hide_a_failed_ping(self):
        Path(self.tmp.name, "ping").write_text(
            '#!/bin/sh\n[ "$2" = 2 ] && exit 0\n'
            'printf "%s\\n" "5 packets transmitted, 5 received, 0% packet loss"\nexit 2\n')
        result = subprocess.run([sys.executable, HELPER, "10.42.1.5"],
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("ping exited with status 2", result.stderr)


if __name__ == "__main__":
    unittest.main()
