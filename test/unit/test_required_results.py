"""Check the default invocation order and the result messages reachable from each playbook."""

from pathlib import Path
import re
import subprocess
import unittest

import yaml

TEST = Path(__file__).resolve().parents[1]
PLAYBOOKS = TEST / "ansible/playbooks"
PREFIX = "network.evpn_gateway_test."


def scenario_plan(scenario):
    script = """
        unset EGA_PLAYBOOKS
        source "$1"
        printf '%s\n' "$EGA_PLAYBOOKS" "${required_results[@]}"
    """
    output = subprocess.check_output(["bash", "-ec", script, "scenario", scenario], text=True)
    runs, *required = output.splitlines()
    return runs.split(), required


def messages(node, directory):
    if isinstance(node, list):
        for child in node:
            yield from messages(child, directory)
    elif isinstance(node, dict):
        for key, value in node.items():
            action = key.removeprefix("ansible.builtin.")
            if action == "debug" and isinstance(value, dict):
                yield value.get("msg")
            elif action in ("include_tasks", "import_tasks", "import_playbook"):
                name = value.get("file") if isinstance(value, dict) else value
                if name and "{{" not in name:
                    yield directory / name.removeprefix(PREFIX)
            elif action in ("include_role", "import_role") and value["name"].startswith(PREFIX):
                role = value["name"].removeprefix(PREFIX)
                tasks = value.get("tasks_from", "main")
                yield TEST / "ansible/roles" / role / "tasks" / f"{tasks}.yml"
            elif action in ("tasks", "pre_tasks", "post_tasks", "block", "always", "rescue"):
                yield from messages(value, directory)


def recorded_results(playbook):
    queue = [PLAYBOOKS / f"{playbook.removeprefix(PREFIX)}.yml"]
    seen = set()
    while queue:
        path = queue.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for item in messages(yaml.safe_load(path.read_text()), path.parent):
            if isinstance(item, Path):
                queue.append(item)
            elif isinstance(item, str) and item.startswith("EGA_RESULT="):
                yield item.removeprefix("EGA_RESULT=")


def entrypoint_records(playbook, name):
    """entrypoint_e2e.sh records a result itself where it replays what the playbook captured (live_alerts).
    The replay is the assertion: promtool on a line of its own, so set -e applies, and the echo next,
    with only comments between, so no branch can separate them."""
    text = (TEST / "e2e/entrypoint_e2e.sh").read_text()
    header = r'(\t+)if \[ "\$playbook" = ' + re.escape(playbook) + r' \]; then\n'
    # \1\t is the body of that very `if`: neither another branch nor a nested block matches.
    body = r'(?:\1\t[^\t\n][^\n]*\n)*?'
    replay = r'\1\tpromtool test rules [^\n|&;#\\]*\n(?:\1\t#[^\n]*\n)*'
    record = r'\1\techo "EGA_RESULT=' + re.escape(name) + r'(?![\w-])'
    return bool(re.search(header + body + replay + record, text))

class RequiredResults(unittest.TestCase):
    def test_every_required_result_is_recorded_by_its_playbook_in_order(self):
        for scenario in sorted(TEST.glob("e2e/scenarios/*.env")):
            with self.subTest(scenario=scenario.name):
                playbooks, required = scenario_plan(scenario)
                runs = iter(playbooks)
                self.assertTrue(required)
                for entry in required:
                    playbook, names = entry.split("=")
                    self.assertIn(playbook, runs, f"{playbook} is not run after the previous required playbook")
                    self.assertTrue(playbook.startswith(PREFIX), playbook)
                    recorded = set(recorded_results(playbook))
                    for name in names.split(","):
                        self.assertTrue(name in recorded or entrypoint_records(playbook, name), f"{playbook} never records {name}")

    def test_multihoming_requires_a_live_redeploy_between_teardowns(self):
        _, required = scenario_plan(TEST / "e2e/scenarios/multihoming.env")
        teardown = PREFIX + "teardown_check=teardown-check"
        self.assertEqual(required[-3:], [teardown, PREFIX + "redeploy=redeploy", teardown])

    def test_comment_is_not_a_result(self):
        task = yaml.safe_load("ansible.builtin.debug:\n  msg: monitoring  # EGA_RESULT=monitoring")
        self.assertEqual(list(messages(task, PLAYBOOKS)), ["monitoring"])


if __name__ == "__main__":
    unittest.main()
