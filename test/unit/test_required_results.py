"""Check that a scenario's required results can be met. entrypoint_e2e.sh matches them in order against the playbooks the
scenario runs and looks for each marker in that playbook's output, which its imported playbooks and the test roles it uses write;
a mistake there fails only at the end of a lab run."""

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
        return array.group(1).split()
    literal = re.search(r'^EGA_PLAYBOOKS="(network\.[^"$]+)"', text, re.M)
    return literal.group(1).split() if literal else []


def recorded_text(playbook):
    """The text of a test playbook, of every test playbook it imports and of every test role's tasks it uses."""
    texts, queue, roles = [], [PLAYBOOKS / f"{playbook[len(PREFIX):]}.yml"], set()
    while queue:
        path = queue.pop()
        if not path.exists():
            continue
        text = path.read_text()
        texts.append(text)
        queue += [path.parent / name for name in re.findall(r"import_playbook:\s*(\S+\.yml)", text)]
        for role in re.findall(r"name:\s*" + re.escape(PREFIX) + r"(\w+)", text):
            if role not in roles:
                roles.add(role)
                queue += sorted((TEST / "ansible/roles" / role / "tasks").glob("*.yml"))
    # A comment that names a marker records nothing. The entrypoint records live-alerts itself after replaying its capture.
    entrypoint = [line for line in (TEST / "e2e/entrypoint_e2e.sh").read_text().splitlines() if 'echo "EGA_RESULT=' in line]
    return "\n".join(re.sub(r"^\s*#.*$", "", text, flags=re.M) for text in texts + entrypoint)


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
                        self.assertRegex(recorded, rf"EGA_RESULT={re.escape(name)}\b", f"{playbook} never records {name}")


if __name__ == "__main__":
    unittest.main()
