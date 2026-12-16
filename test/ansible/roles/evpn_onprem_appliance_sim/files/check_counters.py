"""Wait for probe delivery, then require nft packet counts through a quiet window.

Each check is name=count: exactly that many packets.
"""

import json
import re
import subprocess
import sys
import time

families, table, *checks = sys.argv[1:]
expected = {}
for check in checks:
    name, value = re.fullmatch(r"(\w+)=(\d+)", check).groups()
    expected[name] = int(value)


# A packet that must not show up may be late (a slow FDB miss), so a zero is watched for longer.
quiet = 3 if 0 in expected.values() else 1
deadline = time.monotonic() + 7 + quiet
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
    if any(actual[name] > limit for name, limit in expected.items()) or now >= deadline:
        sys.exit(f"{table}: expected {expected}, observed {actual}")
    if actual == expected:
        if matched_at is None:
            matched_at = now
        elif now - matched_at >= quiet:
            print(f"{table}: observed {actual}")
            break
    time.sleep(0.1)
