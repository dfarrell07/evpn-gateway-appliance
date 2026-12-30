"""Every BGP neighbor the FRR templates protect with BFD needs its own timers line: without one, FRR 10.4.3 keeps a
silently failed peer's session and routes for 30 s after BFD reports it down. Every neighbor needs a short connect
timer: by default FRR waits up to 120 s between attempts, so sessions return long after the network does."""

from pathlib import Path
import re
import unittest

import yaml
from jinja2 import ChainableUndefined, Environment

ROLES = Path(__file__).resolve().parents[2] / "ansible/roles"
APPLIANCE = ROLES / "evpn_onprem_appliance/templates/frr-onprem-appliance.conf.j2"
RELAY = ROLES / "evpn_cloud_infra/templates/frr-infra-relay.conf.j2"
KIND = ROLES.parents[1] / "test/e2e/kind/manifests/frrconfiguration.yml"


class BgpTimers(unittest.TestCase):
    def check(self, template, bfd, others=(), **values):
        config = Environment(trim_blocks=True, undefined=ChainableUndefined).from_string(template.read_text()).render(evpn_bgp_ip="192.0.2.9", **values)
        for option, expected in (("bfd", bfd), ("timers 60 180", bfd), ("timers connect 10", [*bfd, *others])):
            self.assertEqual(re.findall(rf"^ neighbor (\S+) {option}$", config, re.M), expected)

    def test_appliance(self):
        relays = [{"evpn_bgp_ip_resolved": "192.0.2.1"}]
        self.check(APPLIANCE, ["192.0.2.1"], _evpn_onprem_appliance_multihoming=True, _evpn_onprem_appliance_relays=relays)
        # Two relays are protected by BFD without multihoming; one relay is not.
        self.check(APPLIANCE, ["192.0.2.1", "192.0.2.2"], _evpn_onprem_appliance_multihoming=False,
                   _evpn_onprem_appliance_relays=[*relays, {"evpn_bgp_ip_resolved": "192.0.2.2"}])
        self.check(APPLIANCE, [], ["192.0.2.1"], _evpn_onprem_appliance_multihoming=False, _evpn_onprem_appliance_relays=relays)

    def test_relay(self):
        self.check(RELAY, ["192.0.2.3", "192.0.2.1"], ["192.0.2.2"], groups={"cloud_workload": ["workload"], "cloud_infra": ["relay", "relay2"]},
                   hostvars={"workload": {"evpn_bgp_ip": "192.0.2.3"}},
                   _evpn_cloud_infra_onprem_peers=[{"ip": "192.0.2.1", "bfd": True}, {"ip": "192.0.2.2", "bfd": False}])

    def test_kind_speaker(self):
        router, = yaml.safe_load(KIND.read_text())["spec"]["bgp"]["routers"]
        neighbor, = router["neighbors"]
        self.assertEqual(neighbor.get("connectTime"), "10s")
        # frr-k8s removes a timer equal to its default when it merges configurations, leaving no timers line.
        # Whole nonzero seconds, so 1m or 3m cannot hide a default; FRR 10.4.3 also delays BFD down on a zero hold time.
        for value in (neighbor["keepaliveTime"], neighbor["holdTime"]):
            self.assertRegex(value, r"^[1-9][0-9]*s$")
        self.assertNotEqual(neighbor["keepaliveTime"], "60s")
        self.assertNotEqual(neighbor["holdTime"], "180s")


if __name__ == "__main__":
    unittest.main()
