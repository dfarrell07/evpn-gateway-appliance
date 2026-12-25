"""A failed tar must stop the image build instead of embedding a truncated payload."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

EMBED = Path(__file__).resolve().parents[2] / "image/rhel10/embed-payload.py"


class EmbedPayload(unittest.TestCase):
    def test_failed_tar_leaves_no_loadable_image(self):
        for status in (0, 2):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as d:
                Path(d, "rootfs").mkdir()
                Path(d, "tar").write_text(f"#!/bin/sh\necho partial\nexit {status}\n")
                Path(d, "tar").chmod(0o755)
                result = subprocess.run([sys.executable, str(EMBED), f"{d}/rootfs", f"{d}/out", "amd64", "{}"],
                                        env=dict(os.environ, PATH=f"{d}:{os.environ['PATH']}"),
                                        capture_output=True, check=False)
                self.assertEqual(result.returncode, 1 if status else 0)
                # payload-load.sh loads only directories that have a manifest.
                self.assertEqual(Path(d, "out/manifest.json").exists(), not status)
