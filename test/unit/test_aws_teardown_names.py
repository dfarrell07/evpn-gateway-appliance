"""AWS teardown must find every resource main.yml names, or it keeps costing money, and no lookup may go by Project alone,
or teardown deletes resources of others. The names are compared per resource type, so a lookup that swaps two types'
names fails. Only the resources main.yml creates are compared; the Site-to-Site VPN files are not."""

from pathlib import Path
import re
import unittest

import yaml

TASKS = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_aws_infra/tasks"
LOOKUPS = {
    "amazon.aws.ec2_instance_info": "instance",
    "amazon.aws.ec2_security_group_info": "security-group",
    "amazon.aws.ec2_transit_gateway_info": "transit-gateway",
    "amazon.aws.ec2_transit_gateway_vpc_attachment_info": "transit-gateway-attachment",
    "amazon.aws.ec2_vpc_igw_info": "internet-gateway",
    "amazon.aws.ec2_vpc_net_info": "vpc",
    "amazon.aws.ec2_vpc_subnet_info": "subnet",
}


def names(text):
    return set(re.findall(r"evpn_aws_project_name }}-([\w-]+)", text))


def tasks(items):
    for task in items:
        yield task
        for key in ("block", "rescue", "always"):
            yield from tasks(task.get(key, []))


def provisioned():
    """The Name tag of each resource main.yml creates, by resource type."""
    found = {}
    for kind, name in re.findall(r"ResourceType=([\w-]+),Tags=\[\{Key=Name,Value=\{\{\s*evpn_aws_project_name }}-([\w-]+)}",
                                 (TASKS / "main.yml").read_text()):
        found.setdefault(kind, set()).add(name)
    return found


class TeardownNames(unittest.TestCase):
    def test_lookups_match_exactly_the_provisioned_names(self):
        looked_up = {}
        for task in tasks(yaml.safe_load((TASKS / "teardown.yml").read_text())):
            for module, args in task.items():
                if module.endswith("_info"):
                    self.assertIn(module, LOOKUPS, task["name"])
                    self.assertIn("tag:Project", args["filters"], task["name"])
                    found = names(str(args["filters"]["tag:Name"]))
                    self.assertTrue(found, task["name"])
                    looked_up.setdefault(LOOKUPS[module], set()).update(found)
        self.assertEqual(looked_up, provisioned())
        self.assertEqual(set(looked_up), set(LOOKUPS.values()))
