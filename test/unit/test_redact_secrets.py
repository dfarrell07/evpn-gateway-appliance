"""The secret filter and the scan that backs it: a leak must be replaced, then fail the scenario."""

from pathlib import Path
import re
import subprocess
import tempfile
import unittest

E2E = Path(__file__).resolve().parents[1] / "e2e"
REDACT = E2E / "redact_secrets.sh"
MARK = "EGA_SECRET_REDACTED"
# Built from parts: the repository's own key scan would flag a literal PEM header in this file.
BEGIN, END = "-----BEGIN ", "-----END "
WG_KEY = "A" * 43 + "="
# A variable dump of the collection's WireGuard key cache, as YAML, JSON and key=value.
WG_DUMPS = (f"wg_client_private: {WG_KEY}", f'    "wg_server_private": "{WG_KEY}",', f"wg_client_private={WG_KEY}")
PEM = f"{BEGIN}OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXk\n{END}OPENSSH PRIVATE KEY-----\n"


def redact(text):
    return subprocess.run(["bash", str(REDACT)], input=text, capture_output=True, text=True, check=True).stdout


def scan(*files):
    """Run scan_for_secrets, the function copied out of entrypoint_e2e.sh, on the files; returns its exit status."""
    source = (E2E / "entrypoint_e2e.sh").read_text()
    function = re.search(r"^scan_for_secrets\(\) \{\n.*?^\}\n", source, re.M | re.S).group(0)
    run = subprocess.run(["bash", "-c", function + 'scan_for_secrets "$@"', "scan", *files],
                         capture_output=True, text=True, check=False)
    return run.returncode


class RedactSecrets(unittest.TestCase):
    def test_ordinary_lines_pass_unchanged(self):
        text = "TASK [x]\nok: [relay]\nprivate key rotation is not a key\n"
        self.assertEqual(redact(text), text)

    def test_key_material_lines_are_replaced(self):
        for line in ("auth: TEST_ONLY_EGA_IPSEC_psk_1", "PrivateKey = abcd", "  PresharedKey=abcd",
                     f"{BEGIN}RSA PRIVATE KEY----- abc {END}RSA PRIVATE KEY-----"):
            with self.subTest(line=line):
                self.assertEqual(redact(f"before\n{line}\nafter\n"), f"before\n{MARK}\nafter\n")

    def test_wireguard_key_variables_are_replaced(self):
        for line in WG_DUMPS:
            with self.subTest(line=line):
                self.assertEqual(redact(f"{line}\n"), f"{MARK}\n")

    def test_a_wireguard_key_template_is_not_a_leak(self):
        text = 'wg_server_private: "{{ lookup_result.stdout }}"\n'
        self.assertEqual(redact(text), text)

    def test_a_pem_block_is_replaced_line_by_line(self):
        self.assertEqual(redact(f"before\n{PEM}after\n"), f"before\n{MARK}\n{MARK}\n{MARK}\nafter\n")

    def test_an_unterminated_pem_block_is_replaced_to_the_end(self):
        out = redact(f"before\n{BEGIN}PRIVATE KEY-----\nMIIEvQ\nmore\n")
        self.assertEqual(out, f"before\n{MARK}\n{MARK}\n{MARK}\n")


class ScanForSecrets(unittest.TestCase):
    def test_the_scan_passes_clean_files_and_fails_on_a_leak_or_a_marker(self):
        with tempfile.TemporaryDirectory() as d:
            clean = Path(d, "clean.log")
            clean.write_text("TASK [x]\nok\n")
            self.assertEqual(scan(d), 0)
            for name, text in (("marker", MARK), ("psk", "TEST_ONLY_EGA_IPSEC_x"), ("pem", PEM),
                               ("wg", "PrivateKey = aaaa"), ("wgvar", WG_DUMPS[1])):
                with self.subTest(leak=name):
                    leak = Path(d, f"{name}.log")
                    leak.write_text(text + "\n")
                    self.assertEqual(scan(d), 1)
                    self.assertEqual(scan(leak), 1)
                    leak.unlink()

    def test_a_scan_that_cannot_read_its_input_is_not_clean(self):
        self.assertEqual(scan("/nonexistent-ega-dir"), 1)  # grep exits 2: the function reports a failed scan


if __name__ == "__main__":
    unittest.main()
