"""AWS teardown must find every resource main.yml names, or it keeps costing money, and no lookup may go by Project alone,
or teardown deletes resources of others."""

from pathlib import Path
import re
import unittest

import yaml

TASKS = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_aws_infra/tasks"


class TeardownNames(unittest.TestCase):
    def test_lookups_match_exactly_the_provisioned_names(self):
        def names(text):
            return set(re.findall(r"evpn_aws_project_name }}-([\w-]+)", text))

        teardown = (TASKS / "teardown.yml").read_text()
        self.assertEqual(names(teardown), names((TASKS / "main.yml").read_text()))
        for task in yaml.safe_load(teardown):
            for module, args in task.items():
                if module.endswith("_info"):
                    self.assertTrue(names(str(args["filters"]["tag:Name"])), task["name"])

    def test_each_lookup_asks_for_the_names_of_its_own_resource_type(self):
        # The set test above passes when two lookups swap their names: the union is unchanged, but each lookup finds
        # nothing and the resources stay up. Pin every lookup module to the Name tags main.yml gives that type.
        expected = {
            "amazon.aws.ec2_instance_info": {"infra-router", "workload-router"},
            "amazon.aws.ec2_security_group_info": {"infra-router-sg", "workload-router-sg"},
            "amazon.aws.ec2_transit_gateway_info": {"tgw"},
            "amazon.aws.ec2_transit_gateway_vpc_attachment_info": {"tgw-infra", "tgw-workload"},
            "amazon.aws.ec2_vpc_igw_info": {"infra-igw", "workload-igw"},
            "amazon.aws.ec2_vpc_net_info": {"infra-vpc", "workload-vpc"},
            "amazon.aws.ec2_vpc_subnet_info": {"infra-public", "workload-public"},
        }
        found = {}
        for task in yaml.safe_load((TASKS / "teardown.yml").read_text()):
            for module, args in task.items():
                if module.endswith("_info"):
                    pattern = r"evpn_aws_project_name }}-([\w-]+)"
                    found.setdefault(module, set()).update(re.findall(pattern, str(args["filters"]["tag:Name"])))
        self.assertEqual(found, expected)
