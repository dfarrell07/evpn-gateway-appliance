#!/usr/bin/env python3
"""Decide whether ping traffic lost or duplicated anything.

ping_check.py [--netns NS] PING_ARGS...
    Wait for a reply without duplicates (neighbor discovery, MAC learning or a converging path floods
    the first ones), then require every reply of one 5-echo batch, none duplicated.
ping_check.py --judge N
    Apply the same rule to the output of one `ping -c N` read from stdin, such as a pod's.
ping_check.py --sample DIR --bound SECONDS [--grace SECONDS] [--strict-start] [--netns NS] PING_ARGS...
    Send numbered echoes every 0.2 s through a reply to an echo sent after DIR/run is removed.
    Every request from the first reply through that final sequence must be answered within 1 s, none
    duplicated, except for losses whose first and last echo are at most SECONDS apart (0: none may be lost).
    With --strict-start, judge from request 1, so loss before the first reply counts.
    With --grace, the caller creates DIR/recovered once the fault is over (for frr_restart_loss, when the restart returns):
    the first reply after the last loss must then arrive within the grace SECONDS of that moment. The file holds
    the seconds the caller took to write it after that moment, so a delayed marker cannot start the clock late.
ping_check.py --mark DIR EPOCH
    Write DIR/recovered for a fault that ended at EPOCH (seconds since 1970 on this host's clock), holding the
    seconds since then. EPOCH comes from the node that saw the fault end, so that node and the host running this
    must share one clock source (chrony); a marker that cannot be read as a non-negative number fails the sample.
"""

import math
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


def marked_at(text, seen):
    """When the fault ended on the sampler's clock: seen, less the seconds the marker file says it was written late.

    Raise ValueError for a marker that is not a finite, non-negative number of seconds."""
    try:
        late = float(text.strip())
    except ValueError:
        late = math.nan
    if not math.isfinite(late) or late < 0:
        raise ValueError(f"the recovered marker holds {text.strip()[:40]!r}, not a number of seconds")
    return seen - late


def resumed_after(arrivals, marker):
    """Seconds from marker to the first reply after the last unanswered echo (0: none lost); None without a marker."""
    if marker is None or not arrivals:
        return None
    lost = [seq for seq in range(min(arrivals), max(arrivals) + 1) if seq not in arrivals]
    if not lost:
        return 0.0
    return max(0.0, min(time for seq, time in arrivals.items() if seq > lost[-1]) - marker)


def judge_sample(lines, last, bound, resumed=None, grace=None, strict_start=False):
    """Return why a numbered sample failed, or None; last is the reply that ended the sample.

    With a grace, resumed is when forwarding came back, in seconds after the caller marked the fault over."""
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
    first = 1 if strict_start else min(answered)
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
    if grace is not None:
        if resumed is None:
            return "the fault was never marked over (no recovered file), so the loss after it was not judged"
        if resumed > grace:
            return f"forwarding came back {resumed:.1f} s after the fault was over, beyond the {grace:g} s grace"
    return None


def sample(directory, bound, probe):
    """Require transmit progress through a reply to an echo sent after the stop.

    Return the output, why it cannot be judged (None when it can), that reply and when forwarding resumed. The window
    lets every earlier echo that is still in flight be answered before it is counted as lost."""
    run = Path(directory, "run")
    run.touch()
    master, slave = pty.openpty()  # a terminal, so ping writes each line as it happens
    proc = subprocess.Popen(probe, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave)
    os.close(slave)
    lines, pending = [], ""
    sent_at, outstanding_at = {}, {}
    stopped_at = last = deadline = interrupt_at = None
    interrupted = False
    arrivals, marker, marker_error = {}, None, None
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
                    if not arrivals:
                        Path(directory, "ready").touch()  # judging starts here, so the fault may too
                    arrivals.setdefault(seq, timestamp)
                    if stopped_at is not None and last is None and sent_at[seq] > stopped_at:
                        last = seq
                        interrupt_at = time.monotonic() + TIMEOUT_MS / 1000
            if marker is None and marker_error is None and Path(directory, "recovered").exists():
                try:
                    recovered = Path(directory, "recovered")
                    marker = marked_at(recovered.read_text(), recovered.stat().st_mtime)
                except (OSError, ValueError) as err:
                    marker_error = str(err)
            end_at = interrupt_at if last is not None else deadline
            if not interrupted and end_at is not None and time.monotonic() >= end_at:
                interrupted = True
                proc.send_signal(signal.SIGINT)
    os.close(master)
    lines += [pending] if pending else []
    proc.wait()
    if marker_error:
        return lines, marker_error, None, None
    if not interrupted or proc.returncode or any("ping: sendmsg:" in line for line in lines):
        return lines, f"ping exited early or had a send error (status {proc.returncode})", None, None
    if last is not None:
        # Prefer the send time derived from the RTT. Outstanding notices are timestamped
        # one send later, so allow an extra interval when comparing progress observations.
        progress = outstanding_at | sent_at
        times = [progress.get(seq) for seq in range(min(arrivals), last + 1)]
        if None in times:
            return lines, "ping's output does not show when every echo was sent", None, None
        gap = max((right - left for left, right in zip(times, times[1:])), default=0)
        if gap > MAX_TRANSMIT_GAP + INTERVAL:
            return lines, f"ping sent nothing for {gap:.1f} s (busy host?), so loss then cannot be judged", None, None
    return lines, None, last, resumed_after({seq: when for seq, when in arrivals.items() if seq <= (last or 0)}, marker)


def write_marker(directory, event, now=None):
    """Create directory/recovered holding the seconds since event (epoch seconds, the caller's clock), atomically."""
    late = max(0.0, (time.time() if now is None else now) - float(event))
    temporary = Path(directory, "recovered.new")
    temporary.write_text(f"{late:.3f}\n")
    temporary.replace(Path(directory, "recovered"))


def main(args):
    if args[:1] == ["--mark"] and len(args) == 3:
        write_marker(args[1], args[2])
        return
    if args[:1] == ["--judge"]:
        if len(args) != 2 or not args[1].isdecimal() or int(args[1]) < 1:
            fail("--judge requires a positive expected echo count")
        text = sys.stdin.read()
        print(text, end="")
        fail(judge_batch(text, int(args[1])))
    directory = grace = None
    strict_start = False
    if args[:1] == ["--sample"] and args[2:3] == ["--bound"]:
        directory, bound, args = args[1], float(args[3]), args[4:]
        if args[:1] == ["--grace"]:
            grace, args = float(args[1]), args[2:]
        if args[:1] == ["--strict-start"]:
            strict_start, args = True, args[1:]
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
        lines, broken, last, resumed = sample(
            directory, bound, [*prefix, "-n", "-D", "-O", "-U", "-S", "65536", "-i", str(INTERVAL), *args])
        print("\n".join(lines))
        fail(broken or judge_sample(lines, last, bound, resumed, grace, strict_start))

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
