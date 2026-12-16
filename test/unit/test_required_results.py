"""Check that a scenario's required results can be met. entrypoint_e2e.sh matches them in order against the playbooks the
scenario runs and looks for each marker in that playbook's output, which its imported playbooks and the test role tasks it reaches write;
a mistake there fails only at the end of a lab run. A marker that a `when:` can skip is not followed: it is no check."""

from pathlib import Path
import re
import unittest

TEST = Path(__file__).resolve().parents[1]
PLAYBOOKS = TEST / "ansible/playbooks"
PREFIX = "network.evpn_gateway_test."


def scenario_playbooks(text):
    """The playbooks a scenario runs by default: its ega_default_playbooks array or its literal EGA_PLAYBOOKS."""
    array = re.search(r"^ega_default_playbooks=\(\n(.*?)^\)", text, re.M | re.S)
    if array:
        return re.sub(r"#.*", "", array.group(1)).split()
    literal = re.search(r'^EGA_PLAYBOOKS="(network\.[^"$]+)"', text, re.M)
    return literal.group(1).split() if literal else []


def indent(line):
    return len(line) - len(line.lstrip())


def role_uses(text):
    """The (role, tasks file) pairs a text uses: each name: network.evpn_gateway_test.<role> with the tasks_from beside it."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        match = re.match(r"\s*(?:- )?name:\s*" + re.escape(PREFIX) + r"(\w+)\s*$", line)
        if not match:
            continue
        beside = []
        for walk in (range(i - 1, -1, -1), range(i + 1, len(lines))):
            for j in walk:
                if lines[j].strip() and indent(lines[j]) < indent(line):
                    break
                beside.append(lines[j])
        tasks_from = "main"
        for other in beside:
            found = re.match(r"\s*tasks_from:\s*(\w+)\s*$", other)
            if found and indent(other) == indent(line):
                tasks_from = found.group(1)
        yield match.group(1), tasks_from + ".yml"


def recorded_text(playbook):
    """The uncommented text of a test playbook, of every test playbook it imports and of the test role task files it reaches:
    the file a role is used with (main.yml unless tasks_from names another) and the files that file includes."""
    texts, queue, seen = [], [PLAYBOOKS / f"{playbook[len(PREFIX):]}.yml"], set()
    while queue:
        path = queue.pop()
        if path in seen or not path.exists():
            continue
        seen.add(path)
        text = "\n".join(line for line in path.read_text().split("\n") if not line.lstrip().startswith("#"))
        texts.append(text)
        if path.parent == PLAYBOOKS:
            queue += [path.parent / name for name in re.findall(r"import_playbook:\s*(\S+\.yml)", text)]
        else:
            queue += [path.parent / name for name in re.findall(r"(?:include|import)_tasks:\s*(\S+\.yml)", text)]
        queue += [TEST / "ansible/roles" / role / "tasks" / name for role, name in role_uses(text)]
    return "\n".join(texts)


def entrypoint_records(playbook, name):
    """entrypoint_e2e.sh records a result itself where it replays what the playbook captured (live_alerts).
    The replay is the assertion: promtool on a line of its own, so set -e applies, and only then the echo."""
    text = (TEST / "e2e/entrypoint_e2e.sh").read_text()
    guard = r'\[ "\$playbook" = ' + re.escape(playbook) + r" \][^\n]*\n"
    branch = r"(?:(?!\t+else\b)[^\n]*\n)*?"
    replay = r"\t+promtool test rules [^\n|&;#\\]*\n"
    record = r'\t+echo "EGA_RESULT=' + re.escape(name) + r'(?![\w-])'
    return bool(re.search(guard + branch + replay + branch + record, text))


class RequiredResults(unittest.TestCase):
    def test_every_required_result_is_recorded_by_its_playbook_in_order(self):
        for scenario in sorted(TEST.glob("e2e/scenarios/*.env")):
            text = scenario.read_text()
            required = re.findall(r"^\s*(?:required_results=\()?(network\.[\w.]+)=([a-z0-9,-]+)", text, re.M)
            runs = iter(scenario_playbooks(text))
            with self.subTest(scenario=scenario.name):
                self.assertTrue(required)
                for playbook, names in required:
                    # The entrypoint takes the entries in order: each must be reached after the one before it.
                    self.assertIn(playbook, runs, f"{playbook} is not run after the previous required playbook")
                    self.assertTrue(playbook.startswith(PREFIX), playbook)
                    recorded = recorded_text(playbook)
                    for name in names.split(","):
                        self.assertTrue(
                            re.search(rf"EGA_RESULT={re.escape(name)}(?![\w-])", recorded) or entrypoint_records(playbook, name),
                            f"{playbook} never records {name}",
                        )


if __name__ == "__main__":
    unittest.main()
