"""Regression cases for the transport preflight harness."""
from pathlib import Path
import runpy
import unittest


preflight = runpy.run_path(str(Path(__file__).parents[1] / "preflight/run.py"))


class PreflightTest(unittest.TestCase):
    def test_read_only_requires_every_host(self):
        def read_only(output):
            return preflight["read_only"](0, output, "relay", "appliance")

        ran = "\nTASK [Require the workload MTU to fit the transport] ***\nok: [relay]\nok: [appliance]\n"
        recap = "PLAY RECAP ***\nrelay : ok=2 changed=0 unreachable=0 failed=0\n"
        both = recap + "appliance : ok=1 changed=0 unreachable=0 failed=0\n"
        for output in ("PLAY RECAP ***\n", recap, both.replace("ok=1", "ok=0"),
                       both.replace("changed=0", "changed=1"), both.replace("failed=0", "failed=1"),
                       both.replace("unreachable=0", "unreachable=1"), "Gathering Facts\n" + both):
            with self.subTest(output=output):
                self.assertFalse(read_only(ran + output))
        self.assertTrue(read_only(ran + both))
        # A clean recap alone, as inventory validation leaves it, is not a preflight.
        self.assertFalse(read_only(both))
