#!/usr/bin/env python3
"""Decide whether ping traffic lost or duplicated anything.

ping_check.py [--netns NS] PING_ARGS...
    Wait for a reply without duplicates (neighbor discovery, MAC learning or a converging path floods
    the first ones), then require every reply of one 5-echo batch, none duplicated.
ping_check.py --judge N
    Apply the same rule to the output of one `ping -c N` read from stdin, such as a pod's.
ping_check.py --sample DIR --bound SECONDS [--netns NS] PING_ARGS...
    Send numbered echoes every 0.2 s through a reply to an echo sent after DIR/run is removed.
    Every request from the first reply through that final sequence must be answered within 1 s, none
    duplicated, except for losses whose first and last echo are at most SECONDS apart (0: none may be lost).
"""

import os
from pathlib import Path
import pty
import re
import select
import signal
import subprocess
import sys
import time

INTERVAL = 0.2
TIMEOUT_MS = 1000
MAX_TRANSMIT_GAP = 1.0
REPLY = re.compile(r" bytes from .*\b(?:icmp_)?seq=(\d+)\b.* time=([\d.]+) ms")
BAD_REPLY = re.compile(r"\((?:DIFFERENT ADDRESS|BAD CHECKSUM)!\)")
TIMESTAMP = re.compile(r"^\[([\d.]+)\] ")
OUTSTANDING = re.compile(r"no answer yet for icmp_seq=(\d+)\b")
SUMMARY = re.compile(r"^(\d+) packets transmitted, (\d+) (?:packets )?received((?:, [^,\n]+)*)$", re.M)
DUPLICATE_HINT = ("duplicate replies: a loop, or a kernel without the FDB next hops these labs need "
                  "(test/e2e/README.md)")


def judge_batch(text, expected_count):
    """Return why one `ping -c N` output shows loss or duplicates, or None when it shows neither."""
    # Output read through a PTY, as ansible.builtin.script's is, ends each line in CRLF.
    text = text.replace("\r\n", "\n")
    summaries = SUMMARY.findall(text)
    if len(summaries) != 1:
        return f"expected one ping summary, found {len(summaries)}"
    sent, received, rest = summaries[0]
    if int(sent) == 0:
        return "no echo requests were sent"
    if int(sent) != expected_count:
        return f"expected {expected_count} echo requests, sent {sent}"
    if received != sent:
        return f"{received} of {sent} echo requests answered"
    # Duplicates and errors sit between "received" and the loss figure in iputils and busybox.
    extra = [part for part in rest.split(", ")[1:] if not re.fullmatch(r"0(\.0+)?% packet loss|time \d+ms", part)]
    if "DUP!" in text or any("duplicates" in part for part in extra):
        return DUPLICATE_HINT
    if "DIFFERENT ADDRESS!" in text or "BAD CHECKSUM!" in text:
        return "a reply came from another address or with a bad checksum"
    return "unexpected " + ", ".join(extra) if extra else None


def judge_sample(lines, last, bound):
    """Return why a numbered sample failed, or None; last is the reply that ended the sample."""
    answered, seen, duplicated = set(), set(), set()
    sent = {}  # when each echo went out; ping can fall behind its interval, so a count alone understates a loss
    for line in lines:
        stamp, outstanding = TIMESTAMP.match(line), OUTSTANDING.search(line)
        if stamp and outstanding:  # reported at the next send: an estimate, floored by the count
            sent.setdefault(int(outstanding.group(1)), float(stamp.group(1)) - INTERVAL)
        reply = REPLY.search(line)
        if not reply:
            continue
        seq = int(reply.group(1))
        if "DUP!" in line or seq in seen:
            duplicated.add(seq)
        seen.add(seq)
        if stamp:
            sent[seq] = float(stamp.group(1)) - float(reply.group(2)) / 1000
        if float(reply.group(2)) <= TIMEOUT_MS and not BAD_REPLY.search(line):
            answered.add(seq)
    if not answered:
        return "no echo request was answered, so nothing was sampled"
    if duplicated:
        return f"duplicate replies to icmp_seq {sorted(duplicated)}; {DUPLICATE_HINT}"
    if last is None:
        return "no reply arrived after the sample was stopped"
    first = min(answered)
    lost = [seq for seq in range(first, last + 1) if seq not in answered]
    if not lost:
        print(f"loss: 0 echo requests over 0 s, bound {bound:g} s")
    if lost:
        span = (lost[-1] - lost[0] + 1) * INTERVAL
        if lost[0] in sent and lost[-1] in sent:
            span = max(span, sent[lost[-1]] - sent[lost[0]] + INTERVAL)
        span = round(span, 3)
        print(f"loss: {len(lost)} echo requests over {span:g} s, bound {bound:g} s")
        if span > bound:
            return (f"{len(lost)} of {last - first + 1} echo requests unanswered within {TIMEOUT_MS} ms, "
                    f"icmp_seq {lost[0]} to {lost[-1]}: {span:.1f} s exceeds the {bound:g} s bound")
    return None


def sample(directory, bound, probe):
    """Require transmit progress through a reply to an echo sent after the stop.

    Return the output and that reply. The window lets every earlier echo that is still in flight be answered
    before it is counted as lost."""
    run = Path(directory, "run")
    run.touch()
    master, slave = pty.openpty()  # a terminal, so ping writes each line as it happens
    proc = subprocess.Popen(probe, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave)
    os.close(slave)
    lines, pending = [], ""
    sent_at, outstanding_at, timely = {}, {}, set()
    stopped_at = last = deadline = interrupt_at = None
    interrupted = False
    with open(Path(directory, "log"), "w", buffering=1) as log:
        while True:
            readable = select.select([master], [], [], 0.1)[0]
            if stopped_at is None and not run.exists():
                stopped_at, deadline = time.time(), time.monotonic() + bound + 2
            if readable:
                try:
                    data = os.read(master, 4096).decode(errors="replace")
                except OSError:  # EIO once ping has exited
                    data = ""
                if not data:
                    break
                *complete, pending = (pending + data).replace("\r", "").split("\n")
                for line in complete:
                    lines.append(line)
                    log.write(line + "\n")
                    stamp = TIMESTAMP.match(line)
                    if not stamp:
                        continue
                    timestamp = float(stamp.group(1))
                    outstanding = OUTSTANDING.search(line)
                    if outstanding:
                        # iputils reports the preceding unanswered request before its next send.
                        outstanding_at.setdefault(int(outstanding.group(1)), timestamp)
                    reply = REPLY.search(line)
                    if not reply or "DUP!" in line or BAD_REPLY.search(line):
                        continue
                    seq, rtt = int(reply.group(1)), float(reply.group(2))
                    sent_at.setdefault(seq, timestamp - rtt / 1000)
                    if rtt > TIMEOUT_MS:
                        continue
                    if not timely:
                        Path(directory, "ready").touch()  # judging starts here, so the fault may too
                    timely.add(seq)
                    if stopped_at is not None and last is None and sent_at[seq] > stopped_at:
                        last = seq
                        interrupt_at = time.monotonic() + TIMEOUT_MS / 1000
            end_at = interrupt_at if last is not None else deadline
            if not interrupted and end_at is not None and time.monotonic() >= end_at:
                interrupted = True
                proc.send_signal(signal.SIGINT)
    os.close(master)
    lines += [pending] if pending else []
    proc.wait()
    if not interrupted or proc.returncode or any("ping: sendmsg:" in line for line in lines):
        lines.append(f"ping exited before completing the sample or had a send error (status {proc.returncode})")
        return lines, None
    if last is not None:
        # Prefer the send time derived from the RTT. Outstanding notices are timestamped
        # one send later, so allow an extra interval when comparing progress observations.
        progress = outstanding_at | sent_at
        times = [progress.get(seq) for seq in range(min(timely), last + 1)]
        if None in times or any(right - left > MAX_TRANSMIT_GAP + INTERVAL
                                for left, right in zip(times, times[1:])):
            lines.append("ping transmit progress stalled during the sample")
            return lines, None
    return lines, last


def main(args):
    if args[:1] == ["--judge"]:
        if len(args) != 2 or not args[1].isdecimal() or int(args[1]) < 1:
            fail("--judge requires a positive expected echo count")
        text = sys.stdin.read()
        print(text, end="")
        fail(judge_batch(text, int(args[1])))
    directory = None
    if args[:1] == ["--sample"] and args[2:3] == ["--bound"]:
        directory, bound, args = args[1], float(args[3]), args[4:]
    lossless = args[:1] == ["--lossless"]  # the path has converged: even a warm-up probe may not be lost
    if lossless:
        args = args[1:]
    prefix = ["ping"]
    if args[:1] == ["--netns"]:
        prefix, args = ["ip", "netns", "exec", args[1], "ping"], args[2:]
    if directory:
        # Use userspace RTT so subtracting it from the reply's print timestamp also
        # accounts for any wait between kernel receipt and ping reading the reply.
        # By default ping's send buffer holds only a few echoes. Once an outage outlasts the ARP entry, echoes queue
        # there and ping blocks for 1 s at a time, so on a slow host MAX_TRANSMIT_GAP fails an outage within its bound.
        lines, last = sample(directory, bound, [*prefix, "-n", "-D", "-O", "-U", "-S", "65536", "-i", str(INTERVAL), *args])
        print("\n".join(lines))
        fail(judge_sample(lines, last, bound))

    replied = False
    for attempt in range(20):
        warmup = subprocess.run([*prefix, "-c", "2", *args], capture_output=True, text=True)
        if lossless and (warmup.returncode or " 0% packet loss" not in warmup.stdout):
            print(warmup.stdout + warmup.stderr, end="")
            fail("a probe was lost after convergence")
        if warmup.returncode == 0:
            replied = True
            if "duplicates" not in warmup.stdout and "DUP!" not in warmup.stdout:
                break
        if attempt < 19:
            time.sleep(1)
    # Duplicates that never stop go on to the batch, which reports and fails them.
    if not replied:
        fail("no reply to 20 probes")
    batch_count = 5
    batch = subprocess.run([*prefix, "-c", str(batch_count), *args], stdout=subprocess.PIPE, text=True)
    print(batch.stdout, end="")
    fail(judge_batch(batch.stdout, batch_count) or (f"ping exited with status {batch.returncode}" if batch.returncode else None))


def fail(reason):
    sys.exit(f"FAIL: {reason}" if reason else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
