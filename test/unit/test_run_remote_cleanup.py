"""Check which exit cleanup run_remote.sh runs for each EGA_STAGE, with skopeo, sudo, ssh and scp stubbed."""

import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "test/e2e/run_remote.sh"
STUB = '#!/bin/sh\nprintf "%s\\n" "${0##*/} $*" >> "$D/log"\ncase "$*" in *lane.sh*) [ -z "$FAIL_LANE" ] || exit 3 ;; esac\n'
WORK_DIR = re.compile(r"[\s;']/tmp/ega/work(?:[\s;']|$)")


def teardown(stage, remote, fail_lane=False):
    """Return the exit teardown command line that run_remote.sh sends to the target."""
    with tempfile.TemporaryDirectory() as d:
        for name in ("skopeo", "sudo", "ssh", "scp"):
            Path(d, name).write_text(STUB)
            Path(d, name).chmod(0o755)
        env = dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d, SSH_REMOTE=remote, FRR_IMAGE="f",
                   NODE_EXPORTER_IMAGE="n", ARTIFACTS=f"{d}/artifacts", FAIL_LANE="1" if fail_lane else "")
        if stage:
            env["EGA_STAGE"] = stage
        else:
            env.pop("EGA_STAGE", None)
        rc = subprocess.run(["bash", str(SCRIPT)], capture_output=True, env=env).returncode
        assert rc == (3 if fail_lane else 0), f"run_remote.sh exited {rc}"
        lines = [line for line in Path(d, "log").read_text().splitlines() if "podman rm -f mirror" in line]
        assert lines, "run_remote.sh ran no teardown"
        return lines[-1]


class RunRemoteCleanup(unittest.TestCase):
    def test_only_a_deploy_stage_keeps_the_work_dir_of_the_lab_it_leaves_up(self):
        for remote in ("", "user@vm"):
            for stage, removed in (("", True), ("full", True), ("deploy", False), ("destroy", True)):
                with self.subTest(remote=remote or "local", stage=stage or "unset"):
                    self.assertEqual(bool(WORK_DIR.search(teardown(stage, remote))), removed)

    def test_a_failed_deploy_still_keeps_the_work_dir(self):
        # The entrypoint leaves a deploy lab up even when the deploy fails, for inspection.
        for remote in ("", "user@vm"):
            with self.subTest(remote=remote or "local"):
                self.assertFalse(WORK_DIR.search(teardown("deploy", remote, fail_lane=True)))


if __name__ == "__main__":
    unittest.main()
