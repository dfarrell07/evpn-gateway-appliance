"""Check the nm_networking modify scenario's policy-rule patterns against `ip rule show` lines."""

import re
from pathlib import Path
import unittest

SCENARIO = (Path(__file__).resolve().parents[2]
            / "ansible/extensions/molecule/evpn_onprem_appliance/nm_networking/modify/side_effect.yml")
# The two rule shapes `ip rule show` prints for a VPC, with the tab it puts after the priority.
LOOKUP = "300{n}:\tfrom all to 10.{vpc}.0.0/16 lookup {table} suppress_prefixlength 15"
BLACKHOLE = "300{n}:\tfrom all to 10.{vpc}.0.0/16 blackhole"


class PolicyRulePatterns(unittest.TestCase):
    def patterns(self):
        found = re.findall(r"select\('match', '(\^300[0-3]:[^']*)'\)", SCENARIO.read_text())
        self.assertEqual(len(found), 4)
        return [re.compile(p) for p in found]

    def test_each_pattern_matches_its_rule_with_or_without_a_proto_field(self):
        lines = [LOOKUP.format(n=0, vpc=100, table="main"), BLACKHOLE.format(n=1, vpc=100),
                 LOOKUP.format(n=2, vpc=200, table=254), BLACKHOLE.format(n=3, vpc=200)]
        for pattern, line in zip(self.patterns(), lines):
            for suffix in ("", " proto static", " proto kernel"):
                self.assertTrue(pattern.match(line + suffix), line + suffix)

    def test_blackhole_patterns_also_match_the_lookup_main_form(self):
        # Some iproute2 versions print the blackhole rule's action as `lookup main blackhole`.
        for pattern, line in zip(self.patterns()[1::2], [BLACKHOLE.format(n=1, vpc=100), BLACKHOLE.format(n=3, vpc=200)]):
            line = line.replace(" blackhole", " lookup main blackhole")
            for suffix in ("", " proto static"):
                self.assertTrue(pattern.match(line + suffix), line + suffix)
            self.assertFalse(pattern.match(line.replace("main", "local")), line)

    def test_other_trailing_text_still_fails(self):
        for pattern, line in zip(self.patterns(), [LOOKUP.format(n=0, vpc=100, table="main"),
                                                  BLACKHOLE.format(n=1, vpc=100),
                                                  LOOKUP.format(n=2, vpc=200, table="main"),
                                                  BLACKHOLE.format(n=3, vpc=200)]):
            for suffix in (" proto", " extra", " proto static extra"):
                self.assertFalse(pattern.match(line + suffix), line + suffix)


if __name__ == "__main__":
    unittest.main()
