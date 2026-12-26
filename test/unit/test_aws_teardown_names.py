"""AWS teardown must select only the resources provisioning creates, by their Name tags."""

from collections import defaultdict
from pathlib import Path
import re
import unittest

import yaml

TASKS = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_aws_infra/tasks"
PREFIX = "{{ evpn_aws_project_name }}"
LOOKUPS = {"vpc": "ec2_vpc_net_info", "subnet": "ec2_vpc_subnet_info", "internet-gateway": "ec2_vpc_igw_info",
           "transit-gateway": "ec2_transit_gateway_info",
           "transit-gateway-attachment": "ec2_transit_gateway_vpc_attachment_info",
           "security-group": "ec2_security_group_info", "instance": "ec2_instance_info"}


class TeardownNames(unittest.TestCase):
    def test_each_lookup_matches_the_names_provisioning_gives_that_resource(self):
        created = defaultdict(set)
        for kind, name in re.findall(r"ResourceType=([a-z-]+),Tags=\[\{Key=Name,Value=\{\{\s*evpn_aws_project_name"
                                     r" \}\}(-[a-z-]+)\}", (TASKS / "main.yml").read_text()):
            created[f"amazon.aws.{LOOKUPS[kind]}"].add(PREFIX + name)
        matched = {}
        for task in yaml.safe_load((TASKS / "teardown.yml").read_text()):
            module = next((k for k in task if k.startswith("amazon.aws.") and k.endswith("_info")), None)
            if module:
                filters = task[module]["filters"]
                self.assertEqual(filters.get("tag:Project"), PREFIX, task["name"])
                matched[module] = set(filters.get("tag:Name") or [])
        self.assertEqual(matched, dict(created))


if __name__ == "__main__":
    unittest.main()
