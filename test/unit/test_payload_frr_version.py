"""Check that the payload FRR version helper reads libfrr from an embed-payload.py layout."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


def payload(tmp: Path, files: dict[str, bytes]) -> Path:
    rootfs = tmp / "rootfs"
    for name, data in files.items():
        path = rootfs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    out = tmp / "payload"
    subprocess.run([sys.executable, str(ROOT / "image/rhel10/embed-payload.py"), str(rootfs), str(out), "arm64", "{}"],
                   check=True, capture_output=True)
    return out


def version(out: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "image/tools/payload-frr-version.py"), str(out)],
                          capture_output=True, text=True, check=False)


class PayloadFrrVersionTest(unittest.TestCase):
    def test_reads_libfrr_version(self):
        # RHEL's frr package keeps libfrr under /usr/lib64/frr/; upstream builds use /usr/lib64/ or /usr/lib/.
        for lib in ("usr/lib64/frr/libfrr.so.0.0.0", "usr/lib64/libfrr.so.0.0.0", "usr/lib/libfrr.so.0"):
            with self.subTest(lib=lib), tempfile.TemporaryDirectory() as tmp:
                out = payload(Path(tmp), {
                    "usr/lib/frr/bgpd": b"FRRouting/1.0.0 (not the library)",
                    lib: b"\0ELF\0FRRouting/10.4.3\0more\0",
                })
                res = version(out)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(res.stdout, "10.4.3\n")

    def test_top_layer_wins(self):
        # A libfrr replaced in a later layer is the one that runs: stack a second payload's layer on top.
        with tempfile.TemporaryDirectory() as tmp:
            lower = payload(Path(tmp) / "lower", {"usr/lib64/frr/libfrr.so.0": b"FRRouting/10.4.3"})
            upper = payload(Path(tmp) / "upper", {"usr/lib64/frr/libfrr.so.0": b"FRRouting/10.5.1"})
            manifest = json.loads((lower / "manifest.json").read_text())
            [layer] = json.loads((upper / "manifest.json").read_text())["layers"]
            shutil.copy(upper / layer["digest"].split(":", 1)[1], lower)
            manifest["layers"].append(layer)
            (lower / "manifest.json").write_text(json.dumps(manifest))
            res = version(lower)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "10.5.1\n")

    def test_fails_without_libfrr(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = version(payload(Path(tmp), {"usr/bin/node_exporter": b"FRRouting/10.4.3"}))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("no libfrr version string", res.stderr)


if __name__ == "__main__":
    unittest.main()
