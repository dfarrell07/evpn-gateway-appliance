"""Check that every e2e scenario with a workload asserts the workload peers in its standalone health check."""

import re
from pathlib import Path
import unittest

import yaml

E2E = Path(__file__).resolve().parents[1] / "e2e"
WORKLOAD = ("network.evpn_gateway_test.deploy_workload", "network.evpn_gateway_test.evpn_cudn_fixture")
HEALTH = "network.evpn_gateway.health_check"


def playbooks(env):
    """The scenario's default playbook list: the array or the quoted string after EGA_PLAYBOOKS."""
    text = re.sub(r"#.*", "", env.read_text())
    return re.findall(r"network\.evpn_gateway(?:_test)?\.\w+", text)


def inventory_vars(name):
    merged = {}
    group_vars = E2E / "inventory" / name / "group_vars"
    for path in sorted([*group_vars.glob("all.yml"), *group_vars.glob("all/*.yml")]):
        merged.update(yaml.safe_load(path.read_text()) or {})
    return merged


class E2eInventoryHealth(unittest.TestCase):
    def test_scenarios_with_a_workload_check_its_peers(self):
        checked = 0
        for env in sorted((E2E / "scenarios").glob("*.env")):
            plays = playbooks(env)
            if HEALTH not in plays or not any(p in plays[:plays.index(HEALTH)] for p in WORKLOAD):
                continue
            checked += 1
            with self.subTest(scenario=env.stem):
                inventory = E2E / "inventory" / env.stem
                self.assertEqual(inventory_vars(env.stem).get("evpn_health_check_workload"), True,
                                 f"{inventory} does not set evpn_health_check_workload: true")
        self.assertGreaterEqual(checked, 4)


if __name__ == "__main__":
    unittest.main()
