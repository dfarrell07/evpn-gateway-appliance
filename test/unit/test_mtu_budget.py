"""The appliance role enforces the same workload MTU per transport that the preflight role checks.

The roles run on their own, so each holds the table; this keeps them equal. A transport the
appliance's table omits keeps the default 1500 there, so the preflight table must give it 1500.
Also checks the MTU the appliance picks, and that the lab lanes turn the controls on.
"""

from pathlib import Path
import unittest

import jinja2
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "ansible/roles"


def load(role, name):
    return yaml.safe_load((ROLES / role / "vars/main.yml").read_text())[name]


def workload_mtu(**hostvars):
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["bool"] = lambda value: str(value).lower() in ("true", "yes", "on", "1")
    for name in ("_evpn_onprem_appliance_inner_mtu", "_evpn_onprem_appliance_mtu_controls",
                 "_evpn_onprem_appliance_workload_mtu"):
        value = load("evpn_onprem_appliance", name)
        hostvars[name] = env.from_string(value).render(hostvars) if isinstance(value, str) else value
    return int(hostvars["_evpn_onprem_appliance_workload_mtu"])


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

    def test_appliance_picks_the_declared_mtu_or_the_budget_and_1500_when_safe(self):
        # Every lane declares its transport's budget, so no lane tells these cases apart.
        for expected, hostvars in (
                (1300, {"evpn_transport_type": "wireguard", "evpn_transport_mtu_mode": "unsafe",
                        "evpn_preflight_workload_mtu": 1300}),
                (1370, {"evpn_transport_type": "wireguard", "evpn_transport_mtu_mode": "unsafe"}),
                (1388, {"evpn_transport_type": "aws_vpn", "evpn_transport_mtu_mode": "unsafe"}),
                (1500, {"evpn_transport_type": "wireguard", "evpn_transport_mtu_mode": "safe",
                        "evpn_preflight_workload_mtu": 1300}),
                (1500, {"evpn_transport_type": "aws_vpn"})):
            with self.subTest(**hostvars):
                self.assertEqual(workload_mtu(**hostvars), expected)

    def test_the_lab_lanes_turn_the_mtu_controls_on(self):
        # The lanes' probes require the controls only in unsafe mode; without it they just report and pass.
        for inventory in ("emulated/group_vars/all.yml", "ipsec/group_vars/all/ipsec.yml", "kind/group_vars/all.yml"):
            with self.subTest(inventory):
                hostvars = yaml.safe_load((ROOT / "test/e2e/inventory" / inventory).read_text())
                self.assertEqual(hostvars.get("evpn_transport_mtu_mode"), "unsafe")


if __name__ == "__main__":
    unittest.main()
