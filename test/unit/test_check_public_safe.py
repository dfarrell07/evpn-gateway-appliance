"""Each public-safety rule must stop its kind of leak. Samples are joined at run time so the scan passes here."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCAN = Path(__file__).resolve().parents[2] / "plans/context/evpn-aws/tools/check-public-safe.py"
PUBLIC_IP = ".".join(("54", "12", "34", "56"))
LEAKS = {
    "email address": "jane.doe@" + "customer.example.com",
    "IPv4 address": PUBLIC_IP,
    "12-digit account ID": "arn:aws:iam::" + "1234" * 3 + ":root",
    "AWS access key ID": "AKIA" + "A1" * 8,
    "token": "ghp_" + "a1" * 18,
    "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
    "SSH public key": "ssh-ed25519 " + "AAAA" + "b2" * 20,
    "internal chat, private document or ticket link": "https://acme.slack" + ".com/archives/C01",
    "support-case number": "support case" + " 01234567",
    "secret assignment": "password" + ": hunter2hunter2",
}


def scan(content, *args, name="notes.md"):
    """Scan a directory holding one file; return the exit status and output."""
    with tempfile.TemporaryDirectory() as d:
        Path(d, name).write_bytes(content if isinstance(content, bytes) else content.encode())
        result = subprocess.run([sys.executable, str(SCAN), *args, d], capture_output=True, text=True, check=False)
        return result.returncode, result.stdout.replace(f"{d}/", "")


class CheckPublicSafe(unittest.TestCase):
    def test_each_kind_of_leak_fails(self):
        for kind, leak in LEAKS.items():
            with self.subTest(kind=kind):
                status, output = scan(f"fine\nsee {leak} here\n", "--allow-private")
                self.assertEqual(status, 1)
                self.assertIn(f"notes.md:2: {kind}: ", output)

    def test_unusual_file_names_are_scanned(self):
        for name in ("Containerfile", "main.tf", "hosts.yml.j2", ".env"):
            with self.subTest(name=name):
                self.assertEqual(scan(LEAKS["token"], name=name)[0], 1)

    def test_private_addresses_fail_unless_allowed(self):
        for address in (("10", "1", "2", "3"), ("100", "64", "0", "1")):
            with self.subTest(address=address):
                self.assertEqual(scan(".".join(address))[0], 1)
                self.assertEqual(scan(".".join(address), "--allow-private")[0], 0)

    def test_marker_accepts_only_its_own_line(self):
        self.assertEqual(scan(f"{PUBLIC_IP}  # public-safe: ok\n")[0], 0)
        self.assertEqual(scan(f"{PUBLIC_IP}  # public-safe: ok\n{PUBLIC_IP}\n")[0], 1)

    def test_listed_terms_fail_in_any_case(self):
        with tempfile.NamedTemporaryFile("w") as terms:
            terms.write("# private names\n\nAcme Corp\n")
            terms.flush()
            status, output = scan("for ACME corp\n", "--terms", terms.name)
            self.assertEqual((status, output), (1, "notes.md:1: listed term: acme corp\n"))
            self.assertEqual(scan("# private names\n", "--terms", terms.name)[0], 0)
