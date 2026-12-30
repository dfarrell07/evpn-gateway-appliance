"""Exercise the kind teardown against a stub runtime and firewall."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SETUP = Path(__file__).resolve().parents[1] / "e2e/kind/setup-cluster.sh"


class KindTeardown(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.state = self.root / "host-state"
        self.state.mkdir()
        self.stub("kind", 'echo ega-kind')
        self.stub("podman", "exit 0")
        self.stub("sysctl", "exit 0")

    def stub(self, name, script):
        path = self.root / name
        path.write_text("#!/bin/sh\n" + script + "\n")
        path.chmod(0o755)

    def destroy(self):
        return subprocess.run([SETUP, "teardown", self.root, "ega-kind", "manual"], cwd=self.root,
                              env=dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}"),
                              capture_output=True, text=True, check=False)

    def test_restore_removes_the_jump_before_the_chain(self):
        self.stub("iptables", 'echo "$*" >>calls')
        (self.state / "iptables-jump").touch()
        (self.state / "iptables-chain").touch()
        self.assertEqual(self.destroy().returncode, 0)
        self.assertEqual((self.root / "calls").read_text(), "-D FORWARD -j DOCKER-USER\n-X DOCKER-USER\n")
        self.assertFalse(self.state.exists())

    def test_a_failed_restore_warns_once_and_is_not_retried(self):
        # A flushed firewall, or a chain someone else now uses: every restore command fails.
        self.stub("iptables", "exit 1")
        (self.state / "iptables-jump").touch()
        (self.state / "iptables-chain").touch()
        result = self.destroy()
        self.assertEqual(result.returncode, 0)
        self.assertIn("iptables -X DOCKER-USER", result.stderr)
        self.assertFalse(self.state.exists())

    def test_settings_are_restored_even_when_the_cluster_delete_fails(self):
        (self.state / "sysctl").write_text("fs.inotify.max_user_instances=128\n")
        self.stub("sysctl", 'echo "$*" >>calls')
        self.stub("kind", 'if [ "$1" = delete ]; then exit 1; fi\necho ega-kind')
        self.assertNotEqual(self.destroy().returncode, 0)
        self.assertEqual((self.root / "calls").read_text(), "-w fs.inotify.max_user_instances=128\n")
        self.assertFalse(self.state.exists())
