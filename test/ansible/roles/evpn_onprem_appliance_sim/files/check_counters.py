"""Wait for probe delivery, then require nft packet counts through a quiet window.

Each check is name=count (exactly that many) or name=count+ (at least that many).
"""

import json
import re
import subprocess
import sys
import time

families, table, *checks = sys.argv[1:]
expected = {}
for check in checks:
    name, value, more = re.fullmatch(r"(\w+)=(\d+)(\+?)", check).groups()
    expected[name] = (">=" if more else "=", int(value))


def met(name, count):
    op, limit = expected[name]
    return count == limit if op == "=" else count >= limit


deadline = time.monotonic() + 8
matched_at = None
while True:
    packets = {}
    for family in families.split(","):
        data = subprocess.check_output(["nft", "-j", "list", "table", family, table])
        for entry in json.loads(data)["nftables"]:
            if "counter" in entry:
                counter = entry["counter"]
                packets[counter["name"]] = counter["packets"]
    actual = {name: packets[name] for name in expected}  # A missing counter is a broken capture.
    now = time.monotonic()
    if any(op == "=" and actual[name] > limit for name, (op, limit) in expected.items()) or now >= deadline:
        sys.exit(f"{table}: expected {expected}, observed {actual}")
    if all(met(name, count) for name, count in actual.items()):
        if matched_at is None:
            matched_at = now
        elif now - matched_at >= 1:
            print(f"{table}: observed {actual}")
            break
    time.sleep(0.1)
