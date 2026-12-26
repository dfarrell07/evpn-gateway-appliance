"""Check that every BGP neighbor the FRR templates protect with BFD also sets its own hold timers.

FRR 10.4.3 starts a 30 s BFD-strict hold timer when BFD reports a neighbor down, instead of resetting the session,
unless the neighbor has a `timers` line. Without one, a silently failed peer keeps the session and its routes for
about 31 s although BFD noticed in about 1 s. Upstream FRR fixed this (ed8692b6fd), after which the line is harmless.
"""

import re
from pathlib import Path
import unittest

import jinja2

ROOT = Path(__file__).resolve().parents[2] / "ansible/roles"
APPLIANCE = ROOT / "evpn_onprem_appliance/templates/frr-onprem-appliance.conf.j2"
RELAY = ROOT / "evpn_cloud_infra/templates/frr-infra-relay.conf.j2"
ENV = jinja2.Environment(trim_blocks=True, undefined=jinja2.ChainableUndefined)


def render(path, context):
    return ENV.from_string(path.read_text()).render(context)


def unprotected(config):
    """Return the BFD neighbors without a `timers` line of their own."""
    bfd = re.findall(r"^ neighbor (\S+) bfd$", config, re.MULTILINE)
    timed = set(re.findall(r"^ neighbor (\S+) timers [1-9]\d* [1-9]\d*$", config, re.MULTILINE))
    return sorted(set(bfd) - timed), sorted(bfd)


APPLIANCE_CONTEXT = {
    "inventory_hostname": "appliance-a", "evpn_bgp_asn": 65001, "evpn_bgp_ip": "10.100.0.11",
    "evpn_transport_type": "wireguard", "_evpn_onprem_appliance_multihoming": True,
    "_evpn_onprem_appliance_relays": [{"evpn_bgp_ip_resolved": "10.100.0.1", "evpn_bgp_asn": 65000}],
}
RELAY_CONTEXT = {
    "inventory_hostname": "relay-a", "evpn_bgp_asn": 65000, "evpn_bgp_ip": "10.100.0.1",
    "evpn_transport_type": "wireguard", "evpn_bgp_workload_asn": 65002,
    "groups": {"cloud_workload": ["workload-a"], "cloud_infra": ["relay-a", "relay-b"]},
    "hostvars": {"workload-a": {"evpn_bgp_ip": "10.200.0.5"}},
    "_evpn_cloud_infra_onprem_peers": [
        {"ip": "10.100.0.11", "asn": 65001, "name": "appliance-a", "bfd": True},
        {"ip": "10.100.0.12", "asn": 65001, "name": "appliance-b", "bfd": False},
    ],
}


class BfdHoldTimers(unittest.TestCase):
    def test_appliance_sets_timers_on_each_bfd_relay(self):
        missing, bfd = unprotected(render(APPLIANCE, APPLIANCE_CONTEXT))
        self.assertEqual(bfd, ["10.100.0.1"])
        self.assertEqual(missing, [])

    def test_relay_sets_timers_on_each_bfd_workload_and_appliance(self):
        missing, bfd = unprotected(render(RELAY, RELAY_CONTEXT))
        self.assertEqual(bfd, ["10.100.0.11", "10.200.0.5"])
        self.assertEqual(missing, [])

    def test_appliance_without_bfd_gets_no_timers(self):
        context = dict(APPLIANCE_CONTEXT, _evpn_onprem_appliance_multihoming=False)
        config = render(APPLIANCE, context)
        self.assertEqual(unprotected(config)[1], [])
        self.assertNotRegex(config, r"neighbor 10\.100\.0\.1 timers")


if __name__ == "__main__":
    unittest.main()
