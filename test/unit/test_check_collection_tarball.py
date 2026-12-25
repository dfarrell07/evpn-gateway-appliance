"""The collection tarball check must refuse files that are not approved for publishing."""

import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

CHECK = Path(__file__).resolve().parents[2] / "ansible/tools/check-collection-tarball.sh"
APPROVED = ("MANIFEST.json", "FILES.json", "README.md", "meta/runtime.yml", "roles/a/tasks/main.yml",
            "tests/sanity/ignore-2.17.txt")


def check(names):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d, "collection.tar.gz")
        with tarfile.open(path, "w:gz") as tar:
            for name in names:
                info = tarfile.TarInfo(name)
                info.size = len(name)
                tar.addfile(info, io.BytesIO(name.encode()))
        return subprocess.run([str(CHECK), str(path)], capture_output=True, text=True, check=False)


class CheckCollectionTarball(unittest.TestCase):
    def test_approved_paths_pass_and_print_the_manifest_digest(self):
        result = check(APPROVED)
        self.assertEqual((result.returncode, result.stdout),
                         (0, hashlib.sha256(b"MANIFEST.json").hexdigest() + "\n"))

    def test_unapproved_path_fails(self):
        for name in ("inventory/hosts.yml", "tests/integration/hosts.yml", "files/roles/x"):
            with self.subTest(name=name):
                result = check((*APPROVED, name))
                self.assertEqual((result.returncode, result.stdout), (1, name + "\n"))

    def test_missing_required_file_fails(self):
        for name in ("MANIFEST.json", "README.md", "meta/runtime.yml"):
            with self.subTest(name=name):
                self.assertNotEqual(check([n for n in APPROVED if n != name]).returncode, 0)
