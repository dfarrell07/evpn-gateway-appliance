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

    def test_budget_is_the_transports_inner_mtu_less_the_vxlan_overhead(self):
        # The lanes declare the MTU, so the tables are not otherwise exercised: a mistake common to both would pass.
        # wg-quick's 1420 on a 1500-byte uplink; AWS VPN with NAT-T and AES-GCM, 1438. IPv4 VXLAN adds 50 bytes.
        for role, name in (("evpn_preflight", "_evpn_preflight_workload_mtu_budget"),
                           ("evpn_onprem_appliance", "_evpn_onprem_appliance_inner_mtu")):
            table = load(role, name)
            self.assertEqual({t: table.get(t) for t in ("wireguard", "aws_vpn")},
                             {"wireguard": 1420 - 50, "aws_vpn": 1438 - 50}, role)


if __name__ == "__main__":
    unittest.main()
