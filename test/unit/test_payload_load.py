"""Check what the boot-time payload loader leaves in container storage, with skopeo and podman stubbed."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

LOADER = Path(__file__).resolve().parents[2] / "image/rhel10/payload-load.sh"
CACHE = "/usr/lib/containers-image-cache"
# The stub store keeps one image ID per reference: skopeo copy sets it to the payload's manifest text.
SKOPEO = """#!/bin/sh
case "$1" in copy) ;; *) exit 64 ;; esac
dest=${4#containers-storage:}
src=${3#dir:}
echo "skopeo copy $dest" >> "$D/calls"
cp "$src/manifest.json" "$D/store/$dest"
"""
PODMAN = """#!/bin/sh
case "$*" in
"image inspect --format {{.Id}} "*) cat "$D/store/${5}" 2>/dev/null || exit 125 ;;
"rmi "*) echo "podman $*" >> "$D/calls"; exit "${RMI_RC:-0}" ;;
*) echo "unexpected podman $*" >> "$D/calls"; exit 64 ;;
esac
"""


class PayloadLoad(unittest.TestCase):
    """Run the shipped loader against payload directories in a scratch cache."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.d = Path(self._tmp.name)
        (self.d / "store").mkdir()
        (self.d / "cache").mkdir()
        for name, text in (("skopeo", SKOPEO), ("podman", PODMAN)):
            (self.d / name).write_text(text)
            (self.d / name).chmod(0o755)
        script = LOADER.read_text().replace(CACHE, str(self.d / "cache"))
        self.assertIn(str(self.d / "cache"), script)
        (self.d / "load.sh").write_text(script)

    def payload(self, name, image_id):
        directory = self.d / "cache" / name
        directory.mkdir(exist_ok=True)
        (directory / "manifest.json").write_text(image_id)

    def load(self, rmi_rc=0):
        env = dict(os.environ, PATH=f"{self.d}:{os.environ['PATH']}", D=str(self.d), RMI_RC=str(rmi_rc))
        (self.d / "calls").write_text("")
        result = subprocess.run(["bash", str(self.d / "load.sh")], capture_output=True, text=True,
                                env=env, check=False)
        return result, (self.d / "calls").read_text().splitlines()

    def test_first_load_and_a_rerun_remove_nothing(self):
        self.payload("frr", "id-1")
        self.payload("node-exporter", "id-2")
        for _ in range(2):
            result, calls = self.load()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sorted(calls), ["skopeo copy frr:embedded", "skopeo copy node-exporter:embedded"])

    def test_an_upgraded_payload_does_not_leave_the_old_image_behind(self):
        self.payload("frr", "id-1")
        self.payload("node-exporter", "id-2")
        self.load()
        self.payload("frr", "id-3")
        result, calls = self.load()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([c for c in calls if c.startswith("podman ")], ["podman rmi id-1"])

    def test_a_failed_removal_does_not_fail_the_unit(self):
        self.payload("frr", "id-1")
        self.load()
        self.payload("frr", "id-3")
        result, _calls = self.load(rmi_rc=1)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
