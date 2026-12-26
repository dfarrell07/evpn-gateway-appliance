"""Check the rules the MSS clamp template renders for both IP families at the workload MTU.

The lab lanes run IPv4 only, so nothing there goes red when an IPv6 rule is dropped or
gets the wrong header allowance. This renders the nft template and checks each rule.
"""

from pathlib import Path
import re
import unittest

import jinja2

TEMPLATE = (Path(__file__).resolve().parents[2]
            / "ansible/roles/evpn_onprem_appliance/templates/ega-mss-clamp.nft.j2")


def render(mtu):
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    text = env.from_string(TEMPLATE.read_text()).render(_evpn_onprem_appliance_workload_mtu=mtu)
    return [re.sub(r"\s+", " ", line.strip()) for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


class MssClampRules(unittest.TestCase):
    def test_every_rule_is_present_at_the_workload_mtu(self):
        rules = render(1370)
        for expected in (
            'oifname "vxlan*" ip protocol != tcp ip length > 1370 counter drop',
            'oifname "vxlan*" meta l4proto != tcp ip6 length > 1330 counter drop',
            "meta protocol ip meta l4proto tcp tcp flags & (syn | rst) == syn tcp option maxseg size > 1330"
            " counter tcp option maxseg size set 1330",
            "meta protocol ip6 meta l4proto tcp tcp flags & (syn | rst) == syn tcp option maxseg size > 1310"
            " counter tcp option maxseg size set 1310",
        ):
            self.assertIn(expected, rules)

    def test_rules_follow_the_mtu(self):
        text = "\n".join(render(1388))
        for number in ("1388", "1348", "1328"):
            self.assertIn(number, text)
        self.assertNotIn("1370", text)

    def test_the_rules_hook_the_bridged_traffic_they_clamp(self):
        # On the input hook the clamp would see only traffic for the appliance itself, and the stretches would go unclamped.
        self.assertIn("type filter hook forward priority filter; policy accept;", render(1370))

    def test_only_the_trunk_bridge_is_filtered_and_the_table_is_replaced_in_one_file(self):
        rules = render(1370)
        self.assertIn("meta ibrname != \"trunk-br\" accept", rules)
        self.assertEqual(rules[:3], ["table bridge ega_mss", "delete table bridge ega_mss", "table bridge ega_mss {"])


if __name__ == "__main__":
    unittest.main()
