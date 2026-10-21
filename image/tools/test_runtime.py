"""Fault injection for runtime orchestration; these tests do not qualify a VM."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest


RUNNER = Path(__file__).with_name("test-runtime.sh")
REVISION = "a" * 40
DEFAULT_BASE = "registry.example/rhel10/rhel-bootc"
FAKE_PODMAN = r'''
import json
import os
from pathlib import Path
import signal
import sys
import time

arguments = sys.argv[1:]
log = Path(os.environ["RUNTIME_TEST_LOG"])
event = {"args": arguments, "artifacts": os.environ.get("ARTIFACT_DIR")}
with log.open("a") as stream:
    stream.write(json.dumps(event) + "\n")
if arguments[0] == "info":
    print(os.environ.get("RUNTIME_TEST_INFO", "v2 false 6.1.0"))
elif arguments[0] == "pull":
    print("pulled", arguments[-1])
    sys.exit(int(os.environ.get("RUNTIME_TEST_PULL_STATUS", "0")))
elif arguments[0] == "tag":
    pass
elif arguments[:2] == ["image", "inspect"]:
    print("sha256:" + "b" * 64, "sha256:" + "c" * 64)
elif arguments[0] == "build":
    print("build stage")
    if os.environ.get("RUNTIME_TEST_BLOCK_BUILD"):
        def terminated(number, frame):
            with log.open("a") as stream:
                stream.write(json.dumps({"args": ["runtime-test-terminated"]}) + "\n")
            sys.exit(128 + number)
        signal.signal(signal.SIGTERM, terminated)
        time.sleep(10)
    if os.environ.get("RUNTIME_TEST_FAIL_BUILD"):
        sys.exit(24)
    for index, value in enumerate(arguments):
        if value == "--iidfile":
            Path(arguments[index + 1]).write_text("sha256:" + "1" * 64 + "\n")
elif arguments[0] == "runtime-test-smoke":
    print("smoke stage")
    if os.environ.get("RUNTIME_TEST_BREAK_CLEANUP_LOG"):
        (Path(os.environ["ARTIFACT_DIR"]).parent / "image-cleanup.log").mkdir()
    sys.exit(int(os.environ.get("RUNTIME_TEST_SMOKE_STATUS", "0")))
elif arguments[0] == "ps":
    print(*os.environ.get("RUNTIME_TEST_WORKING_CONTAINERS", "").split(), sep="\n")
    sys.exit(int(os.environ.get("RUNTIME_TEST_PS_STATUS", "0")))
elif arguments[0] == "rm":
    pass
elif arguments[:2] == ["image", "rm"]:
    time.sleep(float(os.environ.get("RUNTIME_TEST_CLEANUP_SECONDS", "0")))
    # Like native Podman, die of SIGPIPE if the cleanup log reader has gone.
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    print("Untagged:", *arguments[2:], flush=True)
    status = int(os.environ.get("RUNTIME_TEST_CLEANUP_STATUS", "0"))
    if status == 0:
        with log.open("a") as stream:
            stream.write(json.dumps({"args": ["runtime-test-cleanup-completed"]}) + "\n")
    sys.exit(status)
else:
    sys.exit("unexpected podman invocation: " + repr(arguments))
'''


class RuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="ega runtime test ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.image = self.root / "source tree" / "image"
        tools = self.image / "tools"
        tools.mkdir(parents=True)
        self.runner = tools / RUNNER.name
        shutil.copyfile(RUNNER, self.runner)
        (tools / "smoke-nested.sh").write_text(
            '#!/usr/bin/env bash\nset -euo pipefail\npodman runtime-test-smoke "$@"\n'
        )
        (self.image / "rhel10").mkdir()
        self.containerfile = self.image / "rhel10" / "Containerfile"
        self.containerfile.write_text(f"ARG BOOTC_BASE={DEFAULT_BASE}\nFROM ${{BOOTC_BASE}}\n")
        binary = self.root / "bin"
        binary.mkdir()
        podman = binary / "podman"
        podman.write_text(f"#!{sys.executable}\n" + FAKE_PODMAN)
        podman.chmod(0o755)
        self.auth = self.root / "registry credentials.json"
        self.auth.write_text('{"auths": {}}\n')
        self.artifacts = self.root / "runtime artifacts"
        self.log = self.root / "events.jsonl"
        self.environment = {
            key: value for key, value in os.environ.items()
            if not key.startswith("RUNTIME_TEST_")
            and key not in {"BOOTC_BASE", "FRR_IMAGE", "NODE_EXPORTER_IMAGE", "REGISTRY_AUTH_FILE",
                            "SOURCE_REVISION", "ARTIFACT_DIR"}
        }
        self.environment.update(
            PATH=f"{binary}:{os.environ['PATH']}",
            SOURCE_REVISION=REVISION,
            REGISTRY_AUTH_FILE=str(self.auth),
            ARTIFACT_DIR=str(self.artifacts),
            TMPDIR=str(self.root),
            RUNTIME_TEST_LOG=str(self.log),
        )

    def run_runner(self, **overrides: str | None) -> subprocess.CompletedProcess[str]:
        environment = self.environment.copy()
        for key, value in overrides.items():
            if value is None:
                environment.pop(key, None)
            else:
                environment[key] = value
        return subprocess.run(
            ["bash", str(self.runner)], env=environment, cwd=self.root,
            capture_output=True, text=True, timeout=20, check=False,
        )

    def events(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def calls(self) -> list[list[str]]:
        return [event["args"] for event in self.events()]

    def reset_outputs(self) -> None:
        self.log.unlink(missing_ok=True)
        if self.artifacts.exists():
            shutil.rmtree(self.artifacts)

    def assert_no_pull_or_build(self) -> None:
        self.assertFalse(any(call[0] in ("pull", "build") for call in self.calls()))

    def test_success_builds_from_a_run_tag_of_the_base_then_smokes_and_cleans(self) -> None:
        result = self.run_runner()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        events, calls = self.events(), self.calls()
        self.assertEqual([call[0] for call in calls if call[0] in ("pull", "tag", "build", "runtime-test-smoke")],
                         ["pull", "tag", "build", "runtime-test-smoke"])
        pull = next(call for call in calls if call[0] == "pull")
        self.assertEqual(pull, ["pull", "--authfile", str(self.auth.resolve()), DEFAULT_BASE])
        tag = next(call for call in calls if call[0] == "tag")
        self.assertEqual(tag[1], DEFAULT_BASE)
        repository, base_tag = tag[2].split(":", 1)
        self.assertRegex(repository, r"^localhost/ega-runtime-[0-9a-f]{8}$")
        self.assertEqual(base_tag, "base")
        build = next(call for call in calls if call[0] == "build")
        # The build uses the local base tag and gives the credential only to its secret mount.
        for argument in ("--layers=false", "--pull=never", f"BOOTC_BASE={tag[2]}",
                         f"id=dockerconfig,src={self.auth.resolve()}",
                         f"org.opencontainers.image.revision={REVISION}"):
            self.assertIn(argument, build)
        self.assertNotIn("--authfile", build)
        self.assertEqual(build[build.index("-f") + 1], str(self.containerfile.resolve()))
        self.assertEqual(build[-1], str(self.containerfile.parent.resolve()))
        appliance = build[build.index("-t") + 1]
        self.assertEqual(appliance, f"{repository}:appliance")
        smoke = next(item for item in events if item["args"][0] == "runtime-test-smoke")
        self.assertEqual(smoke["args"][1:], [appliance])
        self.assertEqual(Path(smoke["artifacts"]), self.artifacts.resolve() / "smoke")
        removal = [call for call in calls if call[:2] == ["image", "rm"]]
        self.assertEqual(len(removal), 1)
        self.assertCountEqual([argument for argument in removal[0][2:] if not argument.startswith("--")],
                              [appliance, tag[2]])
        self.assertEqual((self.artifacts / "source-revision.txt").read_text(), REVISION + "\n")
        self.assertEqual((self.artifacts / "host-podman.txt").read_text(), "v2 false 6.1.0\n")
        self.assertEqual((self.artifacts / "appliance-image.id").read_text(), "sha256:" + "1" * 64 + "\n")
        self.assertEqual((self.artifacts / "base-image.txt").read_text(),
                         f"{DEFAULT_BASE}\nsha256:{'b' * 64} sha256:{'c' * 64}\n")
        self.assertIn("pulled", (self.artifacts / "base-pull.log").read_text())
        self.assertIn("build stage", (self.artifacts / "appliance-build.log").read_text())
        self.assertIn("smoke stage", (self.artifacts / "smoke.log").read_text())
        self.assertIn("Untagged:", (self.artifacts / "image-cleanup.log").read_text())

    def test_base_override_and_missing_default(self) -> None:
        result = self.run_runner(BOOTC_BASE="quay.example/bootc@sha256:" + "d" * 64)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(next(call for call in self.calls() if call[0] == "pull")[-1],
                         "quay.example/bootc@sha256:" + "d" * 64)
        self.reset_outputs()
        self.containerfile.write_text("FROM scratch\n")
        result = self.run_runner()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assert_no_pull_or_build()

    def test_runtime_prerequisites_prevent_pulls_and_builds(self) -> None:
        for info in ("v2 true", "v1 false"):
            with self.subTest(info=info):
                self.reset_outputs()
                result = self.run_runner(RUNTIME_TEST_INFO=info)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual([call[0] for call in self.calls()], ["info"])

    def test_missing_and_invalid_inputs_prevent_builds(self) -> None:
        cases = (
            {"SOURCE_REVISION": None}, {"SOURCE_REVISION": "main"},
            {"SOURCE_REVISION": "g" * 40}, {"REGISTRY_AUTH_FILE": None},
            {"REGISTRY_AUTH_FILE": str(self.root / "missing")},
            {"ARTIFACT_DIR": None}, {"ARTIFACT_DIR": "relative"},
        )
        for case in cases:
            with self.subTest(case=case):
                result = self.run_runner(**case)
                self.assertNotEqual(result.returncode, 0)
                self.assert_no_pull_or_build()

    def test_auth_inside_build_context_is_rejected(self) -> None:
        inside = self.image / "rhel10" / "auth.json"
        inside.write_text(self.auth.read_text())
        link = self.root / "auth-link"
        link.symlink_to(inside)
        source_link = self.root / "linked source"
        source_link.symlink_to(self.image.parent, target_is_directory=True)
        # Direct, through a symlinked file, and with the runner reached through a symlinked tree.
        for auth, runner in ((inside, self.runner), (link, self.runner),
                             (inside, source_link / "image" / "tools" / RUNNER.name)):
            with self.subTest(auth=auth.name, runner=str(runner)):
                self.runner = runner
                result = self.run_runner(REGISTRY_AUTH_FILE=str(auth))
                self.assertNotEqual(result.returncode, 0)
                self.assert_no_pull_or_build()

    def test_reused_artifacts_are_rejected_without_changing_previous_evidence(self) -> None:
        result = self.run_runner()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        previous = {path.relative_to(self.artifacts): path.read_bytes()
                    for path in self.artifacts.rglob("*") if path.is_file()}
        self.log.unlink()
        result = self.run_runner(SOURCE_REVISION="b" * 40, RUNTIME_TEST_FAIL_BUILD="1")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("empty", result.stderr)
        self.assertEqual(self.events(), [])
        current = {path.relative_to(self.artifacts): path.read_bytes()
                   for path in self.artifacts.rglob("*") if path.is_file()}
        self.assertEqual(current, previous)

    def test_nonempty_artifacts_include_hidden_entries_and_dangling_links(self) -> None:
        for name, kind in ((".previous", "file"), ("\n", "file"),
                           ("old-smoke", "directory"), (".link", "symlink"),
                           ("source-revision.txt", "auth-file"),
                           ("source-revision.txt", "auth-symlink"),
                           ("appliance-build.log", "auth-hardlink")):
            with self.subTest(name=name, kind=kind):
                self.reset_outputs()
                self.artifacts.mkdir()
                entry = self.artifacts / name
                if kind == "directory":
                    entry.mkdir()
                elif kind in ("symlink", "auth-symlink"):
                    entry.symlink_to(self.auth if kind == "auth-symlink" else self.root / "missing")
                elif kind == "auth-hardlink":
                    os.link(self.auth, entry)
                else:
                    entry.write_text(self.auth.read_text() if kind == "auth-file" else "previous evidence")
                auth = entry if kind == "auth-file" else self.auth
                original_auth = auth.read_bytes()
                result = self.run_runner(REGISTRY_AUTH_FILE=str(auth))
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(self.events(), [])
                self.assertEqual(list(self.artifacts.iterdir()), [entry])
                self.assertEqual(auth.read_bytes(), original_auth)

    @unittest.skipIf(os.geteuid() == 0, "root bypasses directory access permissions")
    def test_inaccessible_artifacts_are_rejected(self) -> None:
        self.artifacts.mkdir()
        for mode in (0o300, 0o600):
            with self.subTest(mode=oct(mode)):
                self.artifacts.chmod(mode)
                try:
                    result = self.run_runner()
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertEqual(self.events(), [])
                finally:
                    self.artifacts.chmod(0o700)
                self.assertEqual(list(self.artifacts.iterdir()), [])

    def test_pull_or_build_failure_stops_pipeline_and_preserves_status(self) -> None:
        for override, status in (({"RUNTIME_TEST_PULL_STATUS": "23"}, 23), ({"RUNTIME_TEST_FAIL_BUILD": "1"}, 24)):
            with self.subTest(override=override):
                self.reset_outputs()
                result = self.run_runner(**override)
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                calls = self.calls()
                self.assertFalse(any(call[0] == "runtime-test-smoke" for call in calls))
                self.assertTrue(any(call[:2] == ["image", "rm"] for call in calls))

    def test_smoke_failure_is_not_hidden_by_cleanup(self) -> None:
        result = self.run_runner(RUNTIME_TEST_SMOKE_STATUS="37", RUNTIME_TEST_CLEANUP_STATUS="41")
        self.assertEqual(result.returncode, 37, result.stdout + result.stderr)
        self.assertTrue(any(call[:2] == ["image", "rm"] for call in self.calls()))

    def test_cleanup_removes_only_this_runs_interrupted_build_containers(self) -> None:
        result = self.run_runner(RUNTIME_TEST_FAIL_BUILD="1", RUNTIME_TEST_WORKING_CONTAINERS="c1 c2")
        self.assertEqual(result.returncode, 24, result.stdout + result.stderr)
        calls = self.calls()
        repository = next(call for call in calls if call[0] == "tag")[2].split(":", 1)[0]
        repository = repository.removeprefix("localhost/")
        listing = next(call for call in calls if call[0] == "ps")
        self.assertIn("--external", listing)
        name = listing[listing.index("--filter") + 1].removeprefix("name=")
        # Buildah names a working container after its base image, numbering repeats.
        for container, selected in ((f"{repository}-working-container", True),
                                    (f"{repository}-working-container-1", True),
                                    ("ega-runtime-00000000-working-container", False),
                                    ("centos-bootc-working-container", False),
                                    (f"x{repository}-working-container", False)):
            self.assertEqual(bool(re.search(name, container)), selected, container)
        removal = [call for call in calls if call[0] == "rm"]
        self.assertEqual(removal, [["rm", "--force", "c1", "c2"]])
        self.assertLess(calls.index(removal[0]), calls.index(next(call for call in calls if call[:2] == ["image", "rm"])))

    def test_container_listing_failure_fails_cleanup_but_removes_images(self) -> None:
        result = self.run_runner(RUNTIME_TEST_PS_STATUS="5")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(["runtime-test-cleanup-completed"], self.calls())

    def test_signal_during_cleanup_keeps_status_and_cleanup(self) -> None:
        environment = dict(self.environment, RUNTIME_TEST_SMOKE_STATUS="37", RUNTIME_TEST_CLEANUP_SECONDS="2")
        process = subprocess.Popen(["bash", str(self.runner)], env=environment, cwd=self.root,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not any(call[:2] == ["image", "rm"] for call in self.calls()):
                time.sleep(0.05)
            self.assertTrue(any(call[:2] == ["image", "rm"] for call in self.calls()),
                            "runner did not reach image cleanup")
            os.killpg(process.pid, signal.SIGTERM)
            self.assertEqual(process.wait(timeout=20), 37)
            self.assertTrue((self.artifacts / "image-cleanup.log").is_file())
            self.assertIn(["runtime-test-cleanup-completed"], self.calls())
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()

    def test_cleanup_failure_fails_otherwise_successful_run(self) -> None:
        result = self.run_runner(RUNTIME_TEST_CLEANUP_STATUS="41")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        # A broken log destination must fail without skipping image removal.
        for smoke_status, expected in (("0", 1), ("37", 37)):
            with self.subTest(smoke_status=smoke_status):
                self.reset_outputs()
                result = self.run_runner(RUNTIME_TEST_SMOKE_STATUS=smoke_status,
                                         RUNTIME_TEST_BREAK_CLEANUP_LOG="1")
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                self.assertTrue(any(call[:2] == ["image", "rm"] for call in self.calls()))

    def test_cancellation_with_closed_output_preserves_status(self) -> None:
        for cleanup_status in ("0", "41"):
            with self.subTest(cleanup_status=cleanup_status):
                self.reset_outputs()
                environment = dict(self.environment, RUNTIME_TEST_BLOCK_BUILD="1",
                                   RUNTIME_TEST_CLEANUP_STATUS=cleanup_status)
                process = subprocess.Popen(["bash", str(self.runner)], env=environment, cwd=self.root,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           start_new_session=True)
                try:
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline and not any(call[0] == "build" for call in self.calls()):
                        time.sleep(0.05)
                    self.assertTrue(any(call[0] == "build" for call in self.calls()))
                    process.stdout.close()
                    os.killpg(process.pid, signal.SIGTERM)
                    self.assertEqual(process.wait(timeout=20), 143)
                    self.assertTrue(any(call[:2] == ["image", "rm"] for call in self.calls()))
                    self.assertTrue((self.artifacts / "image-cleanup.log").is_file())
                finally:
                    if process.poll() is None:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
                    process.stdout.close()

    def test_native_timeout_terminates_build_and_runs_cleanup(self) -> None:
        environment = dict(self.environment, RUNTIME_TEST_BLOCK_BUILD="1")
        result = subprocess.run(
            ["timeout", "--kill-after=3s", "5s", "bash", str(self.runner)],
            env=environment, cwd=self.root, capture_output=True, text=True,
            timeout=12, check=False,
        )
        self.assertEqual(result.returncode, 124, result.stdout + result.stderr)
        calls = self.calls()
        self.assertIn(["runtime-test-terminated"], calls)
        self.assertTrue(any(call[:2] == ["image", "rm"] for call in calls))
        self.assertFalse(any(call[0] == "runtime-test-smoke" for call in calls))

    def test_override_values_stay_literal(self) -> None:
        value = "registry.example/payload:tag with spaces; $(touch SHOULD_NOT_EXIST)"
        result = self.run_runner(BOOTC_BASE=value, FRR_IMAGE=value, NODE_EXPORTER_IMAGE=value)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls()
        self.assertEqual(next(call for call in calls if call[0] == "pull")[-1], value)
        self.assertEqual(next(call for call in calls if call[0] == "tag")[1], value)
        build = next(call for call in calls if call[0] == "build")
        for key in ("FRR_IMAGE", "NODE_EXPORTER_IMAGE"):
            self.assertIn(f"{key}={value}", build)
        self.assertFalse((self.root / "SHOULD_NOT_EXIST").exists())
        self.reset_outputs()
        # Unset payload overrides leave the Containerfile defaults.
        result = self.run_runner()
        build = next(call for call in self.calls() if call[0] == "build")
        self.assertFalse(any(argument.startswith(("FRR_IMAGE=", "NODE_EXPORTER_IMAGE=")) for argument in build))


if __name__ == "__main__":
    unittest.main()
