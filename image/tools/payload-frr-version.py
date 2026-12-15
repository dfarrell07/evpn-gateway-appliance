#!/usr/bin/env python3
"""Print the FRR version embedded in a payload written by embed-payload.py.

usage: payload-frr-version.py PAYLOAD_DIR

Reads the version libfrr carries ("FRRouting/X.Y.Z") from the payload's layers, so
it reports what the appliance will run without loading the payload into podman.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tarfile

# /usr/lib64/frr/ on RHEL; /usr/lib/ or /usr/lib/<triplet>/ elsewhere.
LIBFRR = re.compile(r"^(\./)?usr/lib(64)?/([^/]+/)?libfrr\.so(\.[0-9]+)*$")
VERSION = re.compile(rb"FRRouting/([0-9]+\.[0-9]+(?:\.[0-9]+)?)")


def payload_version(payload: str) -> str | None:
    with open(os.path.join(payload, "manifest.json"), encoding="utf-8") as f:
        layers = json.load(f)["layers"]
    # Top layer first: a libfrr a later layer replaced is not the one that runs.
    for layer in reversed(layers):
        path = os.path.join(payload, layer["digest"].split(":", 1)[1])
        with tarfile.open(path, "r:*") as tar:
            for member in tar:
                if member.isfile() and LIBFRR.match(member.name):
                    found = VERSION.search(tar.extractfile(member).read())
                    if found:
                        return found.group(1).decode()
    return None


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__.strip().splitlines()[2])
    version = payload_version(sys.argv[1])
    if version is None:
        sys.exit(f"no libfrr version string in {sys.argv[1]}")
    print(version)


if __name__ == "__main__":
    main()
