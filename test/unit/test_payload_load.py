"""Check that payload-load.sh leaves no replaced payload image behind, with podman and skopeo stubbed."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "image/rhel10/payload-load.sh"
CACHE = "/usr/lib/containers-image-cache"
# The store is a directory with one file per image, named by its ID and holding its tag or nothing.
# With FULL set, replaced images fill it: a copy fails while one is left.
SKOPEO = """#!/bin/sh
[ "$1 $2" = "copy --preserve-digests" ] || exit 2
if [ -n "${FULL:-}" ]; then for f in "$D"/store/*; do [ ! -e "$f" ] || [ -s "$f" ] || exit 1; done; fi
id=$(cat "${3#dir:}/manifest.json")
tag=${4#containers-storage:}
grep -lx "$tag" "$D"/store/* 2>/dev/null | while read -r f; do : > "$f"; done
echo "$tag" > "$D/store/$id"
"""
PODMAN = """#!/bin/sh
[ "$*" = "image prune --force" ] || exit 2
for f in "$D"/store/*; do [ ! -e "$f" ] || [ -s "$f" ] || rm "$f"; done
"""


def setup(d):
    Path(d, "store").mkdir()
    Path(d, "bin").mkdir()
    for name, text in (("skopeo", SKOPEO), ("podman", PODMAN)):
        Path(d, "bin", name).write_text(text)
        Path(d, "bin", name).chmod(0o755)


def run(d, version, full=False):
    for name in ("frr", "node-exporter"):
        Path(d, "cache", name).mkdir(parents=True, exist_ok=True)
        Path(d, "cache", name, "manifest.json").write_text(f"{name}-{version}")
    env = dict(os.environ, PATH=f"{d}/bin:{os.environ['PATH']}", D=d, FULL="1" if full else "")
    script = SCRIPT.read_text().replace(CACHE, f"{d}/cache")
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env, check=False)


def boot(d, version, full=False):
    result = run(d, version, full)
    assert result.returncode == 0, result.stderr
    return {f.name: f.read_text().strip() for f in Path(d, "store").iterdir()}


class PayloadLoad(unittest.TestCase):
    def test_upgrades_leave_only_the_tagged_images(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            for version in (1, 2, 3):
                store = boot(d, version)
                self.assertEqual(store, {f"frr-{version}": "frr:embedded",
                                         f"node-exporter-{version}": "node-exporter:embedded"})

    def test_a_store_full_of_replaced_images_recovers(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            Path(d, "store", "frr-0").write_text("")
            store = boot(d, 1, full=True)
            self.assertEqual(store, {"frr-1": "frr:embedded", "node-exporter-1": "node-exporter:embedded"})

    def test_a_failed_prune_is_reported_and_the_payloads_still_load(self):
        with tempfile.TemporaryDirectory() as d:
            setup(d)
            Path(d, "bin", "podman").write_text("#!/bin/sh\nexit 125\n")
            result = run(d, 1)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr.count("could not remove the replaced payload images"), 2)
            self.assertEqual({f.name for f in Path(d, "store").iterdir()}, {"frr-1", "node-exporter-1"})


if __name__ == "__main__":
    unittest.main()
