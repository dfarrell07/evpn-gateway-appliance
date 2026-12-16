"""Check that the ping helper fails on loss, duplicates and empty batches."""

import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest

HELPER = Path(__file__).resolve().parents[2] / "test/ansible/playbooks/files/ping_check.py"
SPEC = importlib.util.spec_from_file_location("ping_check", HELPER)
ping_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ping_check)

IPUTILS = ("PING 10.42.1.10 (10.42.1.10) from 10.42.1.2 br-vni10100: 56(84) bytes of data.\n"
           "64 bytes from 10.42.1.10: icmp_seq=1 ttl=64 time=0.351 ms\n\n"
           "--- 10.42.1.10 ping statistics ---\n"
           "{summary}\nrtt min/avg/max/mdev = 0.281/0.330/0.351/0.026 ms\n")


def replies(*seqs, time_ms=0.2):
    return [f"64 bytes from 10.42.1.10: icmp_seq={seq} ttl=64 time={time_ms} ms" for seq in seqs]


class JudgeBatch(unittest.TestCase):
    def test_complete_batches_pass(self):
        for summary in ("5 packets transmitted, 5 received, 0% packet loss, time 4005ms",
                        "5 packets transmitted, 5 packets received, 0% packet loss"):  # busybox
            self.assertIsNone(ping_check.judge_batch(IPUTILS.format(summary=summary)), summary)

    def test_crlf_output_from_a_pty_passes(self):
        text = IPUTILS.format(summary="3 packets transmitted, 3 received, 0% packet loss, time 414ms")
        self.assertIsNone(ping_check.judge_batch(text.replace("\n", "\r\n")))

    def test_loss_duplicates_errors_and_empty_batches_fail(self):
        for summary, reason in (
                ("5 packets transmitted, 4 received, 20% packet loss, time 4005ms", "4 of 5"),
                ("5 packets transmitted, 5 received, +1 duplicates, 0% packet loss, time 4005ms", "duplicate"),
                ("5 packets transmitted, 5 packets received, 1 duplicates, 0% packet loss", "duplicate"),
                ("5 packets transmitted, 5 received, +1 errors, 0% packet loss", "errors"),
                ("0 packets transmitted, 0 received", "no echo requests"),
                ("", "found 0")):
            self.assertIn(reason, ping_check.judge_batch(IPUTILS.format(summary=summary)) or "", summary)

    def test_a_duplicate_reply_line_fails_without_a_duplicate_count(self):
        text = IPUTILS.format(summary="5 packets transmitted, 5 received, 0% packet loss")
        self.assertIn("duplicate", ping_check.judge_batch(text + replies(1)[0] + " (DUP!)\n"))


class Command(unittest.TestCase):
    def test_judge_reads_a_pod_batch_from_stdin(self):
        for summary, returncode in (("5 packets transmitted, 5 packets received, 0% packet loss", 0),
                                    ("5 packets transmitted, 4 packets received, 20% packet loss", 1)):
            result = subprocess.run([sys.executable, HELPER, "--judge"], input=IPUTILS.format(summary=summary),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, returncode, result.stderr)


if __name__ == "__main__":
    unittest.main()
