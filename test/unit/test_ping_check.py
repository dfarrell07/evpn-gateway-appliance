"""Check that the ping helper fails on loss, duplicates and empty samples, with ping stubbed."""

import importlib.util
import os
from pathlib import Path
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
# Continuous ping stubbed as the sampler runs it: it numbers echoes, skips $DROP and repeats $DUP. With $LATE,
# the replies to odd echoes from 13 on arrive 0.5 s late, after the replies to the even echoes that follow them.
STUB = """#!/usr/bin/env python3
import os, signal, sys, threading, time
drop, dup = (set(map(int, os.environ.get(name, "").split())) for name in ("DROP", "DUP"))
late = bool(os.environ.get("LATE"))
sent = 0
def summary(*_):
    print(f"\\n--- ping statistics ---\\n{sent} packets transmitted, {sent - len(drop & set(range(1, sent + 1)))} received")
    sys.exit(0 if not drop else 1)
signal.signal(signal.SIGINT, summary)
while True:
    sent += 1
    for copy in range(1 + (sent in dup)) if sent not in drop else ():
        line = f"64 bytes from 10.42.1.10: icmp_seq={sent} ttl=64 time=0.2 ms" + (" (DUP!)" if copy else "")
        if late and sent >= 13 and sent % 2:
            timer = threading.Timer(0.5, print, [line], {"flush": True})
            timer.daemon = True  # like ping, which loses replies still in flight when it exits
            timer.start()
        else:
            print(line, flush=True)
    time.sleep(0.02)
"""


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


class JudgeSample(unittest.TestCase):
    def test_every_request_answered_passes(self):
        self.assertIsNone(ping_check.judge_sample(replies(*range(1, 51)), 50, 0))

    def test_requests_before_the_first_reply_are_warm_up(self):
        self.assertIsNone(ping_check.judge_sample(replies(*range(4, 51)), 50, 0))

    def test_a_single_loss_fails_a_path_that_must_survive(self):
        self.assertIn("icmp_seq 20 to 20", ping_check.judge_sample(replies(*range(1, 20), *range(21, 51)), 50, 0))

    def test_one_outage_within_the_bound_passes_and_beyond_it_fails(self):
        lines = replies(*range(1, 11), *range(21, 51))  # 10 requests unanswered: 2 s
        self.assertIsNone(ping_check.judge_sample(lines, 50, 2))
        self.assertIn("2.0 s exceeds the 1.9 s bound", ping_check.judge_sample(lines, 50, 1.9))

    def test_separate_losses_count_as_one_outage_from_first_to_last(self):
        lines = replies(*range(1, 10), *range(11, 40), *range(41, 51))
        self.assertIn("icmp_seq 10 to 40", ping_check.judge_sample(lines, 50, 2))

    def test_a_late_reply_counts_as_lost(self):
        lines = replies(*range(1, 10), *range(11, 51)) + replies(10, time_ms=1500)
        self.assertIn("icmp_seq 10 to 10", ping_check.judge_sample(lines, 50, 0))

    def test_duplicates_fail_even_inside_the_bound(self):
        for lines in (replies(*range(1, 51)) + [replies(7)[0] + " (DUP!)"], replies(*range(1, 51), 7)):
            self.assertIn("duplicate replies to icmp_seq [7]", ping_check.judge_sample(lines, 50, 60))

    def test_zero_samples_fail(self):
        self.assertIn("nothing was sampled", ping_check.judge_sample(["From 10.42.1.2 icmp_seq=1 Unreachable"], None, 60))

    def test_a_sample_without_a_reply_after_the_stop_fails(self):
        self.assertIn("after the sample was stopped", ping_check.judge_sample(replies(*range(1, 51)), None, 60))

    def test_forwarding_back_within_the_grace_passes_and_beyond_it_fails(self):
        lines = replies(*range(1, 11), *range(21, 51))  # a 2 s outage inside a 60 s bound
        self.assertIsNone(ping_check.judge_sample(lines, 50, 60, resumed=9.9, grace=10))
        self.assertIn("came back 10.5 s after the fault was over, beyond the 10 s grace",
                      ping_check.judge_sample(lines, 50, 60, resumed=10.5, grace=10))

    def test_a_grace_without_a_recovered_marker_fails(self):
        self.assertIn("never marked over", ping_check.judge_sample(replies(*range(1, 51)), 50, 60, grace=10))


class ResumedAfter(unittest.TestCase):
    def test_no_marker_or_no_replies_gives_none(self):
        self.assertIsNone(ping_check.resumed_after({1: 100.0}, None))
        self.assertIsNone(ping_check.resumed_after({}, 100.0))

    def test_no_loss_gives_zero(self):
        self.assertEqual(ping_check.resumed_after({1: 100.0, 2: 100.2, 3: 100.4}, 100.1), 0.0)

    def test_the_first_reply_after_the_last_loss_is_measured_from_the_marker(self):
        arrivals = {1: 100.0, 2: 100.2, 5: 103.0, 6: 103.2}  # 3 and 4 lost
        self.assertAlmostEqual(ping_check.resumed_after(arrivals, 102.0), 1.0)

    def test_a_reply_before_the_marker_counts_as_zero(self):
        self.assertEqual(ping_check.resumed_after({1: 100.0, 3: 100.4}, 105.0), 0.0)


class WriteMarker(unittest.TestCase):
    def test_the_marker_holds_the_seconds_since_the_event_and_leaves_no_temporary_file(self):
        with tempfile.TemporaryDirectory() as directory:
            ping_check.write_marker(directory, "1000.5", now=1007.0)
            self.assertEqual(Path(directory, "recovered").read_text(), "6.500\n")
            self.assertEqual(sorted(path.name for path in Path(directory).iterdir()), ["recovered"])

    def test_an_event_in_the_future_gives_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            ping_check.write_marker(directory, "1010", now=1007.0)
            self.assertEqual(Path(directory, "recovered").read_text(), "0.000\n")

    def test_the_command_line_writes_the_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run([sys.executable, HELPER, "--mark", directory, str(time.time() - 4)], check=True)
            self.assertAlmostEqual(float(Path(directory, "recovered").read_text()), 4.0, delta=1.5)
            self.assertAlmostEqual(ping_check.marked_at(Path(directory, "recovered").read_text(), 50.0), 46.0, delta=1.5)


class MarkedAt(unittest.TestCase):
    def test_a_marker_written_late_moves_the_clock_back_by_its_delay(self):
        self.assertAlmostEqual(ping_check.marked_at("12.5\n", 200.0), 187.5)

    def test_an_empty_unreadable_or_negative_marker_is_an_error(self):
        for text in ("", "\n", "soon", "-3", "nan", "inf"):
            with self.assertRaises(ValueError, msg=text):
                ping_check.marked_at(text, 200.0)

    def test_a_delayed_marker_cannot_make_a_late_recovery_pass(self):
        arrivals = {1: 100.0, 2: 100.2, 40: 108.0, 41: 108.2}  # forwarding back 8 s after the event at 100.0
        seen = 106.0  # the sampler first sees the marker 6 s after the event
        late_start = ping_check.resumed_after(arrivals, seen)
        from_event = ping_check.resumed_after(arrivals, ping_check.marked_at("6.0", seen))
        self.assertAlmostEqual(late_start, 2.0)
        self.assertAlmostEqual(from_event, 8.0)
        self.assertIsNone(ping_check.judge_sample(replies(*range(1, 3), *range(40, 51)), 50, 60, resumed=late_start, grace=5))
        self.assertIn("beyond the 5 s grace",
                      ping_check.judge_sample(replies(*range(1, 3), *range(40, 51)), 50, 60, resumed=from_event, grace=5))


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        Path(self.tmp.name, "ping").write_text(STUB)
        Path(self.tmp.name, "ping").chmod(0o755)
        self.env = dict(os.environ, PATH=self.tmp.name + os.pathsep + os.environ["PATH"])

    def run_sample(self, bound, grace=(), marker=None, **env):
        directory = Path(self.tmp.name, "sample")
        directory.mkdir()
        if marker is not None:
            Path(directory, "recovered").write_text(marker)
        proc = subprocess.Popen([sys.executable, HELPER, "--sample", directory, "--bound", bound, *grace, "-I",
                                 "edge-br.100", "10.42.1.5"], env=dict(self.env, **env), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True)
        deadline = time.monotonic() + 10
        while "icmp_seq=12 " not in (Path(directory, "log").read_text() if Path(directory, "log").exists() else ""):
            self.assertLess(time.monotonic(), deadline, "the sampler never logged a reply")
            time.sleep(0.05)
        Path(directory, "run").unlink()
        output = proc.communicate(timeout=10)[0]
        return proc.returncode, output

    def test_the_sampler_stops_after_one_more_reply_and_passes_a_clean_sample(self):
        returncode, output = self.run_sample("0")
        self.assertEqual(returncode, 0, output)
        self.assertIn("packets transmitted", output)

    def test_the_sampler_gives_echoes_in_flight_their_full_reply_window(self):
        returncode, output = self.run_sample("0", LATE="1")
        self.assertEqual(returncode, 0, output)

    def test_the_sampler_fails_loss_beyond_its_bound(self):
        returncode, output = self.run_sample("0.5", DROP="3 4 5")
        self.assertEqual(returncode, 1, output)
        self.assertIn("icmp_seq 3 to 5: 0.6 s exceeds the 0.5 s bound", output)

    def test_the_sampler_passes_loss_within_its_bound(self):
        returncode, output = self.run_sample("0.6", DROP="3 4 5")
        self.assertEqual(returncode, 0, output)

    def test_the_sampler_fails_duplicates(self):
        returncode, output = self.run_sample("60", DUP="4")
        self.assertEqual(returncode, 1, output)
        self.assertIn("duplicate replies to icmp_seq [4]", output)

    def test_the_sampler_fails_an_unreadable_recovered_marker(self):
        returncode, output = self.run_sample("0", grace=("--grace", "10"), marker="soon")
        self.assertEqual(returncode, 1, output)
        self.assertIn("recovered marker holds 'soon'", output)

    def test_the_sampler_passes_a_valid_recovered_marker(self):
        returncode, output = self.run_sample("0", grace=("--grace", "10"), marker="0.5\n")
        self.assertEqual(returncode, 0, output)

    def test_judge_reads_a_pod_batch_from_stdin(self):
        for summary, returncode in (("5 packets transmitted, 5 packets received, 0% packet loss", 0),
                                    ("5 packets transmitted, 4 packets received, 20% packet loss", 1)):
            result = subprocess.run([sys.executable, HELPER, "--judge"], input=IPUTILS.format(summary=summary),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, returncode, result.stderr)


if __name__ == "__main__":
    unittest.main()
