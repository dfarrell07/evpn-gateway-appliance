"""Check that a test records each result an e2e scenario requires. A scenario without one fails only at the end of its lab run."""

from pathlib import Path
import re
import unittest

TEST = Path(__file__).resolve().parents[1]


class RequiredResults(unittest.TestCase):
    def test_every_required_result_is_recorded(self):
        sources = [*TEST.glob("ansible/**/*.yml"), TEST / "e2e/entrypoint_e2e.sh"]
        recorded = set(re.findall(r"EGA_RESULT=([a-z0-9-]+)", "\n".join(path.read_text() for path in sources)))
        for scenario in sorted(TEST.glob("e2e/scenarios/*.env")):
            required = re.findall(r"^\s*(?:required_results=\()?network\.[\w.]+=([a-z0-9,-]+)", scenario.read_text(), re.M)
            with self.subTest(scenario=scenario.name):
                self.assertTrue(required)
                self.assertLessEqual({name for names in required for name in names.split(",")}, recorded)


if __name__ == "__main__":
    unittest.main()
