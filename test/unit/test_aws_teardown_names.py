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


if __name__ == "__main__":
    unittest.main()
