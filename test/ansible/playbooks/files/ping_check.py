#!/usr/bin/env python3
"""Decide whether ping traffic lost or duplicated anything.

ping_check.py [--netns NS] PING_ARGS...
    Wait for a reply without duplicates (neighbor discovery, MAC learning or a converging path floods
    the first ones), then require every reply of one 5-echo batch, none duplicated.
ping_check.py --judge N
    Apply the same rule to the output of one `ping -c N` read from stdin, such as a pod's.
"""

import re
import subprocess
import sys
import time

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


def main(args):
    if args[:1] == ["--judge"]:
        if len(args) != 2 or not args[1].isdecimal() or int(args[1]) < 1:
            fail("--judge requires a positive expected echo count")
        text = sys.stdin.read()
        print(text, end="")
        fail(judge_batch(text, int(args[1])))
    prefix = ["ping"]
    if args[:1] == ["--netns"]:
        prefix, args = ["ip", "netns", "exec", args[1], "ping"], args[2:]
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
    batch_count = 5
    batch = subprocess.run([*prefix, "-c", str(batch_count), *args], stdout=subprocess.PIPE, text=True)
    print(batch.stdout, end="")
    fail(judge_batch(batch.stdout, batch_count) or (f"ping exited with status {batch.returncode}" if batch.returncode else None))


def fail(reason):
    sys.exit(f"FAIL: {reason}" if reason else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
