#!/usr/bin/env python3
"""Decide whether ping traffic lost or duplicated anything.

ping_check.py [--netns NS] PING_ARGS...
    Wait for a reply without duplicates (neighbor discovery, MAC learning or a converging path floods
    the first ones), then require every reply of one 5-echo batch, none duplicated.
ping_check.py --judge
    Apply the same rule to the output of one `ping -c N` read from stdin, such as a pod's.
ping_check.py --sample DIR --bound SECONDS [--netns NS] PING_ARGS...
    Send numbered echoes every 0.2 s until DIR/run is removed, then until one more reply arrives.
    Every request from the first reply to that last one must be answered within 1 s, none
    duplicated, except for one run of losses spanning at most SECONDS (0: none may be lost).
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
REPLY = re.compile(r" bytes from .*\b(?:icmp_)?seq=(\d+)\b.* time=([\d.]+) ms")
SUMMARY = re.compile(r"^(\d+) packets transmitted, (\d+) (?:packets )?received((?:, [^,\n]+)*)$", re.M)
DUPLICATE_HINT = ("duplicate replies: a loop, or a kernel without the FDB next hops these labs need "
                  "(test/e2e/README.md)")


def judge_batch(text):
    """Return why one `ping -c N` output shows loss or duplicates, or None when it shows neither."""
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


def judge_sample(lines, last, bound):
    """Return why a numbered sample failed, or None; last is the reply that ended the sample."""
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
    return None


def sample(directory, bound, probe):
    """Ping until directory/run disappears and one more reply arrives; return the output and that reply."""
    run = Path(directory, "run")
    run.touch()
    master, slave = pty.openpty()  # a terminal, so ping writes each line as it happens
    proc = subprocess.Popen(probe, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave)
    os.close(slave)
    lines, pending, answered, stop_after, last, deadline = [], "", -1, None, None, None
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
                    if stop_after is not None and last is None and answered > stop_after:
                        last = answered
                        proc.send_signal(signal.SIGINT)
            if stop_after is None and not run.exists():
                stop_after, deadline = answered, time.monotonic() + bound + 2
            if last is None and deadline is not None and time.monotonic() > deadline:
                deadline = None
                proc.send_signal(signal.SIGINT)
    os.close(master)
    lines += [pending] if pending else []
    proc.wait()
    if stop_after is None:
        lines.append(f"ping exited with status {proc.returncode} before the sample was stopped")
    return lines, last


def main(args):
    if args == ["--judge"]:
        text = sys.stdin.read()
        print(text, end="")
        fail(judge_batch(text))
    # --no-warmup, first: count one batch from the first packet, for a check that must see recovery without help.
    warmup_wanted = args[:1] != ["--no-warmup"]
    args = args if warmup_wanted else args[1:]
    directory = None
    if args[:1] == ["--sample"] and args[2:3] == ["--bound"]:
        if not warmup_wanted:
            sys.exit("--no-warmup applies to a batch, not to --sample")
        directory, bound, args = args[1], float(args[3]), args[4:]
    prefix = ["ping"]
    if args[:1] == ["--netns"]:
        prefix, args = ["ip", "netns", "exec", args[1], "ping"], args[2:]
    if directory:
        lines, last = sample(directory, bound, [*prefix, "-n", "-i", str(INTERVAL), *args])
        print("\n".join(lines))
        fail(judge_sample(lines, last, bound))

    replied = False
    for attempt in range(20 if warmup_wanted else 0):
        warmup = subprocess.run([*prefix, "-c", "2", *args], capture_output=True, text=True)
        if warmup.returncode == 0:
            replied = True
            if "duplicates" not in warmup.stdout and "DUP!" not in warmup.stdout:
                break
        if attempt < 19:
            time.sleep(1)
    # Duplicates that never stop go on to the batch, which reports and fails them.
    if warmup_wanted and not replied:
        fail("no reply to 20 probes")
    batch = subprocess.run([*prefix, "-c", "5", *args], stdout=subprocess.PIPE, text=True)
    print(batch.stdout, end="")
    fail(judge_batch(batch.stdout) or (f"ping exited with status {batch.returncode}" if batch.returncode else None))


def fail(reason):
    sys.exit(f"FAIL: {reason}" if reason else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
