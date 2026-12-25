"""Each public-safety rule must stop its kind of leak. Samples are joined at run time so the scan passes here."""

import codecs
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
WEAK = "hunter2" * 2
KEY = "aB3/" * 10 + "xyz="
SECRETS = {
    "AWS credentials file": "aws_secret_access_key = " + KEY,
    "AWS environment": "export AWS_SECRET_ACCESS_KEY=" + KEY,
    "AWS CLI output": '"SecretAccessKey": ' + f'"{KEY}"',
    "prefixed key": "db_password: " + WEAK,
    "JSON": '"password": ' + f'"{WEAK}"',
    "JSON in a string": '\\"password\\": ' + f'\\"{WEAK}\\"',
    "subscript": 'env["API_TOKEN"] = ' + f'"{WEAK}"',
    "punctuation": "password: " + "p@ssw0rd!Long#1",
    "password hash": "password: " + "$6$" + "saltsalt$" + KEY,
    "camel case": '"clientSecret": ' + f'"{WEAK}"',
    "dollar sign": "password: " + "'pa$$w0rd1'",
    "the word example": "password: " + "example" + WEAK,
    "JWT": "token: " + ".".join(("eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxIn0", "c2lnbmF0dXJl")),
    "Libreswan": "192.0.2.1 192.0.2.2 : PSK " + f'"{WEAK}"',
    "WireGuard private key": "PrivateKey = " + KEY,
    "WireGuard preshared key": "PresharedKey = " + KEY,
    "passwd": "passwd=" + WEAK,
    "API key": "api_key: " + WEAK,
    "a quoted value like a variable": 'password: ' + '"prod_db_password"',
    "one after skipped code": "connect(password=get(a),token=" + f'"{WEAK}")',
    "AWS VPN": '"PreSharedKey": ' + f'"{WEAK}"',
}
NOT_SECRETS = (
    "password: {{ vault_password }}",
    "password: '{{ vault_password }}'",
    "password=${DB_PASSWORD}",
    "password = $DB_PASSWORD",
    "password: <your password>",
    "password: example-password",
    "password: ********",
    "psk: TEST_ONLY_0123456789",
    "'secret_preshared_key': 'SYNTHETIC-SECRET'",
    "clientToken: ega-molecule-template-1",
    "private_key_file: /etc/keys/appliance",
    '{{ a }} {{ b }} : PSK "{{ tunnel.key }}"',
    "PrivateKey = {{ wg_private }}",
    'connect(password=os.environ["DB_PASSWORD"], psk=tunnel.pre_shared_key, token=get_token(name))',
    "password=db_password",
    "psk: ega-${RUN_ID}",
    "preshared_key: placeholderplaceholder1",
    "'secret_preshared_key': item.PreSharedKey}]})",
)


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

    def test_each_form_of_secret_fails(self):
        for form, leak in SECRETS.items():
            with self.subTest(form=form):
                status, output = scan(f"{leak}\n")
                self.assertEqual(status, 1)
                self.assertIn("notes.md:1: secret assignment: ", output)

    def test_templates_variables_and_placeholders_pass(self):
        for line in NOT_SECRETS:
            with self.subTest(line=line):
                self.assertEqual(scan(line)[0], 0)

    def test_numbers_that_end_a_sentence_or_name_a_registry_fail(self):
        account = "1234" * 3
        for text in (f"at {PUBLIC_IP}.", f"in {account}.", f"{account}.dkr.ecr.us-east-1.amazonaws.com"):
            with self.subTest(text=text):
                self.assertEqual(scan(text)[0], 1)
        for text in (f"{PUBLIC_IP}.7", f"{PUBLIC_IP}.el10", f"{account}.5"):
            with self.subTest(text=text):
                self.assertEqual(scan(text)[0], 0)

    def test_large_and_utf_16_files_are_scanned(self):
        leak = LEAKS["token"]
        self.assertEqual(scan("fine\n" * 500_000 + leak)[0], 1)
        for bom, encoding in ((codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be")):
            with self.subTest(encoding=encoding):
                self.assertEqual(scan(bom + "fine\n".encode(encoding))[0], 0)
                self.assertEqual(scan(bom + leak.encode(encoding))[0], 1)

    def test_unscanned_input_is_reported(self):
        self.assertEqual(scan(b"\0\1"), (1, "notes.md: not scanned: binary content; delete it, gitignore it or add its suffix to BINARY\n"))
        self.assertEqual(scan(b"\0\1", name="logo.png")[0], 0)
        status, output = scan("fine\n", "no/such/file")
        self.assertEqual((status, output), (1, "no/such/file: not scanned: no such file\n"))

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
