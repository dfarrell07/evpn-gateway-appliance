"""The appliance role enforces the same workload MTU per transport that the preflight role checks.

The roles run on their own, so each holds the table; this keeps them equal. A transport the
appliance's table omits keeps the default 1500 there, so the preflight table must give it 1500.
"""

from pathlib import Path
import unittest

import yaml

ROLES = Path(__file__).resolve().parents[2] / "ansible/roles"


def load(role, name):
    return yaml.safe_load((ROLES / role / "vars/main.yml").read_text())[name]


class MtuBudget(unittest.TestCase):
    def test_both_roles_agree_per_transport(self):
        preflight = load("evpn_preflight", "_evpn_preflight_workload_mtu_budget")
        appliance = load("evpn_onprem_appliance", "_evpn_onprem_appliance_inner_mtu")
        for transport in preflight.keys() | appliance.keys():
            self.assertEqual(appliance.get(transport, 1500), preflight.get(transport),
                             "workload MTU budget differs for " + transport)


if __name__ == "__main__":
    unittest.main()
