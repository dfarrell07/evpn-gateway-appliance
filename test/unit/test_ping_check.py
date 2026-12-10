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
from unittest.mock import Mock, patch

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


class SampleProgress(unittest.TestCase):
    def run_events(self, events):
        with tempfile.TemporaryDirectory() as directory:
            clock = 100.0
            data = b""

            def ready(*_):
                nonlocal clock, data
                clock, line = next(events)
                if line is None:
                    Path(directory, "run").unlink()
                    return ([], [], [])
                data = (line + "\n").encode() if line else b""
                return ([10], [], [])

            probe = Mock(returncode=0)
            with (patch.object(ping_check.pty, "openpty", return_value=(10, 11)),
                  patch.object(ping_check.subprocess, "Popen", return_value=probe),
                  patch.object(ping_check.os, "close"),
                  patch.object(ping_check.os, "read", side_effect=lambda *_: data),
                  patch.object(ping_check.select, "select", side_effect=ready),
                  patch.object(ping_check.time, "time", side_effect=lambda: clock),
                  patch.object(ping_check.time, "monotonic", side_effect=lambda: clock)):
                result = ping_check.sample(directory, 0, ["ping"])
            probe.send_signal.assert_called_once_with(signal.SIGINT)
            self.baseline = Path(directory, "ready").exists()
            return result[:3]

    def test_a_late_reply_does_not_let_the_fault_begin(self):
        for time_ms, baseline in ((1500, False), (12, True)):
            self.run_events(iter([(101.51, "[101.51] " + replies(1, time_ms=time_ms)[0]), (101.60, None),
                                  (101.71, "[101.71] " + replies(2, time_ms=time_ms)[0]), (102.72, "x"),
                                  (103.70, "x"), (103.71, "")]))
            self.assertEqual(self.baseline, baseline)

    def test_an_in_flight_reply_cannot_end_the_sample(self):
        lines, broken, last = self.run_events(iter([
            (100.01, "[100.01] " + replies(1)[0]),
            (100.20, None),
            (100.21, "[100.21] " + replies(2, time_ms=12)[0]),
            (100.41, "[100.41] " + replies(3)[0]),
            (101.42, "[101.42] " + replies(4)[0]),
            (101.43, ""),
        ]))
        self.assertEqual((broken, last), (None, 3), lines)
        self.assertIsNone(ping_check.judge_sample(lines, last, 0))

    def test_a_stalled_transmitter_fails_even_if_it_recovers_after_stop(self):
        lines, broken, last = self.run_events(iter([
            (100.01, "[100.01] " + replies(1)[0]),
            (103.00, None),
            (103.01, "[103.01] " + replies(2)[0]),
            (104.02, "summary"),
            (104.03, ""),
        ]))
        self.assertIsNone(last, lines)
        self.assertIn("ping sent nothing for 3.0 s", broken)

    def test_the_sampler_gives_echoes_in_flight_their_full_reply_window(self):
        lines, broken, last = self.run_events(iter([
            (100.01, "[100.01] " + replies(1)[0]),
            (100.30, None),
            (100.41, "[100.41] no answer yet for icmp_seq=2"),
            (100.412, "[100.412] " + replies(3)[0]),
            (101.19, "[101.19] " + replies(2, time_ms=980)[0]),
            (101.42, "summary"),
            (101.43, ""),
        ]))
        self.assertEqual((broken, last), (None, 3), lines)
        self.assertIsNone(ping_check.judge_sample(lines, last, 0))


class JudgeBatch(unittest.TestCase):
    def test_complete_batches_pass(self):
        for summary in ("5 packets transmitted, 5 received, 0% packet loss, time 4005ms",
                        "5 packets transmitted, 5 packets received, 0% packet loss"):  # busybox
            self.assertIsNone(ping_check.judge_batch(IPUTILS.format(summary=summary), 5), summary)

    def test_crlf_output_from_a_pty_passes(self):
        text = IPUTILS.format(summary="3 packets transmitted, 3 received, 0% packet loss, time 414ms")
        self.assertIsNone(ping_check.judge_batch(text.replace("\n", "\r\n"), 3))

    def test_loss_duplicates_errors_and_empty_batches_fail(self):
        for summary, reason in (
                ("5 packets transmitted, 4 received, 20% packet loss, time 4005ms", "4 of 5"),
                ("5 packets transmitted, 5 received, +1 duplicates, 0% packet loss, time 4005ms", "duplicate"),
                ("5 packets transmitted, 5 packets received, 1 duplicates, 0% packet loss", "duplicate"),
                ("5 packets transmitted, 5 received, +1 errors, 0% packet loss", "errors"),
                ("0 packets transmitted, 0 received", "no echo requests"),
                ("", "found 0")):
            self.assertIn(reason, ping_check.judge_batch(IPUTILS.format(summary=summary), 5) or "", summary)

    def test_a_duplicate_reply_line_fails_without_a_duplicate_count(self):
        text = IPUTILS.format(summary="5 packets transmitted, 5 received, 0% packet loss")
        self.assertIn("duplicate", ping_check.judge_batch(text + replies(1)[0] + " (DUP!)\n", 5))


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

    def test_an_outage_lasts_as_long_as_its_sends_when_ping_falls_behind(self):
        # Echoes 0.5 s apart, 10 to 14 lost: five intervals by count, 2.2 s by the clock.
        lines = [f"[{100 + seq / 2}] 64 bytes from 10.42.1.10: icmp_seq={seq} ttl=64 time=0.2 ms"
                 for seq in range(1, 21) if not 10 <= seq <= 14]
        lines += [f"[{100.5 + seq / 2}] no answer yet for icmp_seq={seq}" for seq in range(10, 15)]
        self.assertIn("exceeds the 1.5 s bound", ping_check.judge_sample(lines, 20, 1.5))

    def test_a_wrong_address_or_corrupted_reply_is_a_loss(self):
        for flag in ("(DIFFERENT ADDRESS!)", "(BAD CHECKSUM!)"):
            lines = replies(1, 2, 3)
            lines[1] += " " + flag
            self.assertIn("icmp_seq 2 to 2", ping_check.judge_sample(lines, 3, 0), flag)

            lines = replies(1, 2, 3) + [replies(2)[0] + " (DUP!) " + flag]
            self.assertIn("duplicate", ping_check.judge_sample(lines, 3, 0), flag)

    def test_zero_samples_fail(self):
        self.assertIn("nothing was sampled", ping_check.judge_sample(["From 10.42.1.2 icmp_seq=1 Unreachable"], None, 60))

    def test_a_sample_without_a_reply_after_the_stop_fails(self):
        self.assertIn("after the sample was stopped", ping_check.judge_sample(replies(*range(1, 51)), None, 60))

    def test_forwarding_back_within_the_grace_passes_and_beyond_it_fails(self):
        lines = replies(*range(1, 11), *range(21, 51))  # a 2 s outage inside a 60 s bound
        self.assertIsNone(ping_check.judge_sample(lines, 50, 60, resumed=9.9, grace=10))
        self.assertIn("came back 10.5 s after the fault was over, beyond the 10 s grace",
                      ping_check.judge_sample(lines, 50, 60, resumed=10.5, grace=10))

    def test_strict_start_counts_requests_before_the_first_reply(self):
        lines = replies(*range(2, 51))
        self.assertIsNone(ping_check.judge_sample(lines, 50, 0))
        self.assertIn("icmp_seq 1 to 1", ping_check.judge_sample(lines, 50, 0, strict_start=True))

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

    def test_with_two_loss_runs_the_last_one_is_measured(self):
        arrivals = {1: 100.0, 3: 101.0, 5: 103.0}  # 2 and 4 lost
        self.assertAlmostEqual(ping_check.resumed_after(arrivals, 102.0), 1.0)

    def test_a_reply_before_the_marker_counts_as_zero(self):
        self.assertEqual(ping_check.resumed_after({1: 100.0, 3: 100.4}, 105.0), 0.0)


class MarkedAt(unittest.TestCase):
    def test_delayed_publication_cannot_shorten_the_outage(self):
        # Published three seconds late, with the first post-loss reply twelve seconds after recovery.
        event = ping_check.marked_at("1000.5\n")
        self.assertEqual(ping_check.resumed_after({1: 999, 3: 1012.5}, event), 12)

    def test_an_empty_unreadable_or_negative_marker_is_an_error(self):
        for text in ("", "\n", "soon", "-3", "nan", "inf"):
            with self.assertRaises(ValueError, msg=text):
                ping_check.marked_at(text)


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

    def test_the_sampler_passes_a_clean_sample(self):
        returncode, output = self.run_sample("0")
        self.assertEqual(returncode, 0, output)
        self.assertIn("packets transmitted", output)

    def test_the_sampler_fails_loss_beyond_its_bound(self):
        returncode, output = self.run_sample("0.5", DROP="3 4 5")
        self.assertEqual(returncode, 1, output)
        self.assertIn("icmp_seq 3 to 5: 0.6 s exceeds the 0.5 s bound", output)

    def test_a_strict_sample_counts_loss_before_the_first_reply(self):
        returncode, output = self.run_sample("0", strict_start=True, DROP="1")
        self.assertEqual(returncode, 1, output)
        self.assertIn("icmp_seq 1 to 1", output)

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

    def test_the_sampler_fails_forwarding_back_beyond_the_grace(self):
        # A marker that took 5 s to write puts the end of the fault 5 s before the file: forwarding came back after that.
        returncode, output = self.run_sample("60", grace=("--grace", "2"), marker=str(time.time() - 5), DROP="3 4 5")
        self.assertEqual(returncode, 1, output)
        self.assertIn("beyond the 2 s grace", output)

    def test_the_sampler_passes_forwarding_back_within_the_grace(self):
        returncode, output = self.run_sample("60", grace=("--grace", "10"), marker=str(time.time()), DROP="3 4 5")
        self.assertEqual(returncode, 0, output)

    def test_no_warmup_sends_one_batch_and_no_probe(self):
        Path(self.tmp.name, "ping").write_text(BATCH_STUB)
        proc = subprocess.run([sys.executable, HELPER, "--no-warmup", "-t", "1", "10.42.1.5"], env=self.env,
                              capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(Path(self.tmp.name, "calls").read_text().split(), ["5"])

    def test_no_warmup_still_fails_loss_and_duplicates(self):
        # The stub exits 0, so only the judging of its summary can fail these.
        for summary, reason in (("5 packets transmitted, 4 received, 20% packet loss", "4 of 5 echo requests answered"),
                                ("5 packets transmitted, 5 received, +1 duplicates, 0% packet loss",
                                 ping_check.DUPLICATE_HINT)):
            with self.subTest(summary=summary):
                Path(self.tmp.name, "ping").write_text(f'#!/bin/sh\necho "{summary}"\n')
                proc = subprocess.run([sys.executable, HELPER, "--no-warmup", "10.42.1.5"], env=self.env,
                                      capture_output=True, text=True, timeout=10)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn(reason, proc.stderr)

    def test_lossless_fails_on_a_lost_warm_up_probe(self):
        for returncode, summary in ((1, "2 packets transmitted, 0 received, 100% packet loss"),
                                    (0, "2 packets transmitted, 1 received, 50% packet loss")):
            lost = subprocess.CompletedProcess([], returncode, summary, "")
            with patch.object(ping_check.subprocess, "run", return_value=lost) as run, \
                    self.assertRaisesRegex(SystemExit, "lost after convergence"):
                ping_check.main(["--lossless", "10.0.0.1"])
            run.assert_called_once_with(["ping", "-c", "2", "10.0.0.1"], capture_output=True, text=True)

    def test_the_default_sends_a_warm_up_probe_first(self):
        Path(self.tmp.name, "ping").write_text(BATCH_STUB)
        proc = subprocess.run([sys.executable, HELPER, "-t", "1", "10.42.1.5"], env=self.env,
                              capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(Path(self.tmp.name, "calls").read_text().split(), ["2", "5"])

    def test_no_warmup_is_rejected_with_a_sample(self):
        proc = subprocess.run([sys.executable, HELPER, "--no-warmup", "--sample", self.tmp.name, "--bound", "0",
                               "10.42.1.5"], env=self.env, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not to --sample", proc.stderr)

    def test_judge_reads_a_pod_batch_from_stdin(self):
        for summary, returncode in (("5 packets transmitted, 5 packets received, 0% packet loss", 0),
                                    ("1 packets transmitted, 1 received, 0% packet loss", 1),
                                    ("5 packets transmitted, 4 packets received, 20% packet loss", 1)):
            result = subprocess.run([sys.executable, HELPER, "--judge", "5"], input=IPUTILS.format(summary=summary),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, returncode, result.stderr)

    def test_a_short_successful_ping_fails_the_five_echo_batch(self):
        Path(self.tmp.name, "ping").write_text(
            '#!/bin/sh\nprintf "%s\\n" "1 packets transmitted, 1 received, 0% packet loss"\n')
        result = subprocess.run([sys.executable, HELPER, "10.42.1.5"],
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("expected 5 echo requests, sent 1", result.stderr)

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
