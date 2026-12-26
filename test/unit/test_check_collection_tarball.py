"""The tarball guard must accept only the approved paths, not names that merely start with one."""

import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

GUARD = Path(__file__).resolve().parents[2] / "ansible/tools/check-collection-tarball.sh"
APPROVED = ["MANIFEST.json", "FILES.json", "README.md", "LICENSE", "galaxy.yml", "bindep.txt",
            "requirements.txt", "meta/", "meta/runtime.yml",
            "roles/", "roles/evpn_frr/tasks/main.yml", "plugins/", "playbooks/deploy.yml", "docs/", "changelogs/",
            "tests/", "tests/sanity/", "tests/sanity/ignore-2.18.txt"]


def check(extra):
    with tempfile.TemporaryDirectory() as tmp:
        tarball = Path(tmp, "collection.tar.gz")
        with tarfile.open(tarball, "w:gz") as archive:
            for name in [*APPROVED, *extra]:
                info = tarfile.TarInfo(name)
                data = b"{}\n" if name == "MANIFEST.json" else b""
                if name.endswith("/"):
                    info.type = tarfile.DIRTYPE
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data) if data else None)
        return subprocess.run(["bash", str(GUARD), str(tarball)], capture_output=True, text=True, check=False)


class TarballGuard(unittest.TestCase):
    """Run the shipped guard on small archives."""

    def test_approved_paths_pass_and_print_the_manifest_digest(self):
        result = check([])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"^[0-9a-f]{64}\n$")

    def test_a_name_that_only_starts_with_an_approved_file_is_refused(self):
        for name in ("README.md.bak", "galaxy.yml.orig", "LICENSE-private", "requirements.txt~", "MANIFEST.json.old"):
            with self.subTest(name=name):
                result = check([name])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(name, result.stdout)

    def test_other_tests_paths_and_unlisted_files_are_refused(self):
        for name in ("tests/unit/test_x.py", "secrets.txt", "meta", "xREADME.md", "backup/roles/x.yml",
                     "README.md/", "LICENSE/x"):
            with self.subTest(name=name):
                self.assertEqual(check([name]).returncode, 1)


if __name__ == "__main__":
    unittest.main()
