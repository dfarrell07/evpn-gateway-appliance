"""Regression cases for the controller-only IPsec harness."""
from pathlib import Path
import runpy
import unittest


ipsec = runpy.run_path(str(Path(__file__).parents[1] / "ipsec/run.py"))


class IPsecTest(unittest.TestCase):
    def test_failure_must_match_the_failed_task(self):
        gateway = "Validate the IPsec customer gateway and tunnel count"
        output = (f"TASK [evpn_onprem_appliance : {gateway}] ***\nok: [appliance-valid]\n"
                  "TASK [evpn_onprem_appliance : Validate IPsec inside networks and ASNs] ***\n"
                  "299    fail_msg: intended reason\n"
                  'fatal: [appliance-valid]: FAILED! => {\n    "msg": "invalid inside networks"\n}\n')
        failure = ipsec["failure"]
        self.assertFalse(failure(output, "task:" + gateway, "appliance-valid"))
        self.assertFalse(failure(output, gateway, "appliance-valid"))
        self.assertFalse(failure(output, "intended reason", "appliance-valid"))
        self.assertTrue(failure(output, "invalid inside networks", "appliance-valid"))
        hidden = (f"TASK [evpn_onprem_appliance : {gateway}] ***\n"
                  'fatal: [appliance-valid]: FAILED! => {"censored": "..."}\n')
        self.assertFalse(failure(hidden, "task:" + gateway, "appliance-peer"))
        self.assertTrue(failure(hidden, "task:" + gateway, "appliance-valid"))
