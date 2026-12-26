"""The public-safety scan must stop each kind of leak. Samples are joined at run time so the scan passes here."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCAN = Path(__file__).resolve().parents[2] / "plans/context/evpn-aws/tools/check-public-safe.py"
WEAK, KEY = "hunter2" * 2, "aB3/" * 10 + "xyz="
LEAKS = (
    "jane.doe@" + "customer.example.com",
    "at " + ".".join(("54", "12", "34", "56")) + ".",
    "1234" * 3 + ".dkr.ecr.us-east-1.amazonaws.com",
    "AKIA" + "A1" * 8,
    "ghp_" + "a1" * 18,
    "-----BEGIN RSA " + "PRIVATE KEY-----",
    "ssh-ed25519 " + "AAAA" + "b2" * 20,
    "https://acme.slack" + ".com/archives/C01",
    "support case" + " 01234567",
    "password" + ": correct-horse",
    "aws_secret_access_key = " + KEY,
    '"SecretAccessKey": ' + f'"{KEY}"',
    "db_password: " + WEAK,
    '\\"password\\": ' + f'\\"{WEAK}\\"',
    "password: " + "p@ssw0rd!Long#1",
    "root:" + "$6$" + "saltsalt$" + KEY + ":19000:0:99999:7:::",
    "password: " + "$y$" + "j9T$saltsalt$" + KEY,
    "<pre_shared_key>" + WEAK + "</pre_shared_key>",
    "Secret access key: " + KEY,
    "192.0.2.1 192.0.2.2 : PSK " + f'"{WEAK}"',
    "PrivateKey = " + KEY,
    "neighbor 192.0.2.1 password " + WEAK,
    "github" + "_pat_" + "a1" * 20,
)
SAFE = (
    "password: {{ vault_password1 }}",
    "password=${DB_PASSWORD_1}",
    "db_password: <your password 1>",
    "psk: TEST_ONLY_0123456789",
    "clientToken: ega-molecule-template-1",
    "connect(psk=tunnel.pre_shared_key, token=tokens[0])",
    "203.0.113.7, 1.2.3.4.5 and 10.1.2.3",
    "copy the private key /etc/wireguard/wg0.key",
)


def scan(text):
    """Scan a directory holding one file; return the exit status."""
    with tempfile.TemporaryDirectory() as d:
        Path(d, "notes").write_text(text)
        return subprocess.run([sys.executable, str(SCAN), "--allow-private", d], stdout=subprocess.DEVNULL, check=False).returncode


class CheckPublicSafe(unittest.TestCase):
    def test_leaks_fail_and_safe_lines_pass(self):
        for want, lines in ((1, LEAKS), (0, SAFE)):
            for line in lines:
                with self.subTest(line=line):
                    self.assertEqual(scan(f"fine\n{line}\n"), want)

    def test_large_file_is_scanned(self):
        self.assertEqual(scan("fine\n" * 500_000 + "a1" * 500_000 + "\n" + LEAKS[0]), 1)

    def test_marker_accepts_only_its_own_line(self):
        self.assertEqual(scan(f"{LEAKS[0]}  # public-safe: ok\n"), 0)
        self.assertEqual(scan(f"{LEAKS[0]}  # public-safe: ok\n{LEAKS[0]}\n"), 1)
