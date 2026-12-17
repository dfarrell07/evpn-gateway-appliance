#!/usr/bin/env python3
"""Decide whether ping traffic lost or duplicated anything.

ping_check.py [--netns NS] PING_ARGS...
    Wait for a reply without duplicates (neighbor discovery, MAC learning or a converging path floods
    the first ones), then require every reply of one 5-echo batch, none duplicated.
ping_check.py --judge
    Apply the same rule to the output of one `ping -c N` read from stdin, such as a pod's.
ping_check.py --sample DIR --bound SECONDS [--grace SECONDS] [--netns NS] PING_ARGS...
    Send numbered echoes every 0.2 s until DIR/run is removed, then until one more reply arrives.
    Every request from the first reply to that last one must be answered within 1 s, none
    duplicated, except for one run of losses spanning at most SECONDS (0: none may be lost).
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
REPLY = re.compile(r" bytes from .*\b(?:icmp_)?seq=(\d+)\b.* time=([\d.]+) ms")
SUMMARY = re.compile(r"^(\d+) packets transmitted, (\d+) (?:packets )?received((?:, [^,\n]+)*)$", re.M)
DUPLICATE_HINT = ("duplicate replies: a loop, or a kernel without the FDB next hops these labs need "
                  "(test/e2e/README.md)")


def judge_batch(text):
    """Return why one `ping -c N` output shows loss or duplicates, or None when it shows neither."""
    # Output read through a PTY, as ansible.builtin.script's is, ends each line in CRLF.
    text = text.replace("\r\n", "\n")
    summaries = SUMMARY.findall(text)
    if len(summaries) != 1:
        return f"expected one ping summary, found {len(summaries)}"
    sent, received, rest = summaries[0]
    if int(sent) == 0:
        return "no echo requests were sent"
    if received != sent:
        return f"{received} of {sent} echo requests answered"
    # Duplicates and errors sit between "received" and the loss figure in iputils and busybox.
    extra = [part for part in rest.split(", ")[1:] if not re.fullmatch(r"0(\.0+)?% packet loss|time \d+ms", part)]
    if "DUP!" in text or any("duplicates" in part for part in extra):
        return DUPLICATE_HINT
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


def judge_sample(lines, last, bound, resumed=None, grace=None):
    """Return why a numbered sample failed, or None; last is the reply that ended the sample.

    With a grace, resumed is when forwarding came back, in seconds after the caller marked the fault over."""
    answered, seen, duplicated = set(), set(), set()
    for line in lines:
        reply = REPLY.search(line)
        if not reply:
            continue
        seq = int(reply.group(1))
        if "DUP!" in line or seq in seen:
            duplicated.add(seq)
        seen.add(seq)
        if float(reply.group(2)) <= TIMEOUT_MS:
            answered.add(seq)
    if not answered:
        return "no echo request was answered, so nothing was sampled"
    if duplicated:
        return f"duplicate replies to icmp_seq {sorted(duplicated)}; {DUPLICATE_HINT}"
    if last is None:
        return "no reply arrived after the sample was stopped"
    first = min(answered)
    lost = [seq for seq in range(first, last + 1) if seq not in answered]
    if lost:
        span = round((lost[-1] - lost[0] + 1) * INTERVAL, 3)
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
    """Ping until directory/run disappears and one more reply arrives, then for one more reply window.

    Return the output and that reply. The window lets every earlier echo that is still in flight be answered
    before it is counted as lost."""
    run = Path(directory, "run")
    run.touch()
    master, slave = pty.openpty()  # a terminal, so ping writes each line as it happens
    proc = subprocess.Popen(probe, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave)
    os.close(slave)
    lines, pending, answered, stop_after, last, deadline, interrupt_at = [], "", -1, None, None, None, None
    arrivals, marker, marker_error = {}, None, None
    with open(Path(directory, "log"), "w", buffering=1) as log:
        while True:
            if select.select([master], [], [], 0.1)[0]:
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
                    reply = REPLY.search(line)
                    if not reply or "DUP!" in line or float(reply.group(2)) > TIMEOUT_MS:
                        continue
                    answered = max(answered, int(reply.group(1)))
                    arrivals.setdefault(int(reply.group(1)), time.monotonic())
                    if stop_after is not None and last is None and answered > stop_after:
                        last = answered
                        interrupt_at = time.monotonic() + TIMEOUT_MS / 1000
            if marker is None and marker_error is None and Path(directory, "recovered").exists():
                try:
                    marker = marked_at(Path(directory, "recovered").read_text(), time.monotonic())
                except (OSError, ValueError) as err:
                    marker_error = str(err)
            if stop_after is None and not run.exists():
                stop_after, deadline = answered, time.monotonic() + bound + 2
            if last is None and deadline is not None and time.monotonic() > deadline:
                deadline = None
                proc.send_signal(signal.SIGINT)
            if interrupt_at is not None and time.monotonic() > interrupt_at:
                interrupt_at = None
                proc.send_signal(signal.SIGINT)
    os.close(master)
    lines += [pending] if pending else []
    proc.wait()
    if marker_error:
        raise ValueError(marker_error)
    if stop_after is None:
        lines.append(f"ping exited with status {proc.returncode} before the sample was stopped")
    return lines, last, resumed_after(arrivals, marker)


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
    if args == ["--judge"]:
        text = sys.stdin.read()
        print(text, end="")
        fail(judge_batch(text))
    directory = grace = None
    if args[:1] == ["--sample"] and args[2:3] == ["--bound"]:
        directory, bound, args = args[1], float(args[3]), args[4:]
        if args[:1] == ["--grace"]:
            grace, args = float(args[1]), args[2:]
    prefix = ["ping"]
    if args[:1] == ["--netns"]:
        prefix, args = ["ip", "netns", "exec", args[1], "ping"], args[2:]
    if directory:
        try:
            lines, last, resumed = sample(directory, bound, [*prefix, "-n", "-i", str(INTERVAL), *args])
        except ValueError as err:
            fail(str(err))
        print("\n".join(lines))
        fail(judge_sample(lines, last, bound, resumed, grace))

    replied = False
    for attempt in range(20):
        warmup = subprocess.run([*prefix, "-c", "2", *args], capture_output=True, text=True)
        if warmup.returncode == 0:
            replied = True
            if "duplicates" not in warmup.stdout and "DUP!" not in warmup.stdout:
                break
        if attempt < 19:
            time.sleep(1)
    # Duplicates that never stop go on to the batch, which reports and fails them.
    if not replied:
        fail("no reply to 20 probes")
    batch = subprocess.run([*prefix, "-c", "5", *args], stdout=subprocess.PIPE, text=True)
    print(batch.stdout, end="")
    fail(judge_batch(batch.stdout) or (f"ping exited with status {batch.returncode}" if batch.returncode else None))


def fail(reason):
    sys.exit(f"FAIL: {reason}" if reason else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
