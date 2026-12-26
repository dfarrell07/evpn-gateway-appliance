"""The AWS connections must be loaded again when the uplink's address is late or changes, and left alone otherwise."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance/files/nm-dispatch-ipsec.sh"
CONF = "conn ega-aws-1\n    right=203.0.113.1\n    rightid=203.0.113.1\nconn ega-aws-2\n    right=203.0.113.2\n"
IPSEC = """#!/bin/sh
[ "$1" = connectionstatus ] || { echo "$*" >> "$D/calls"; exit; }
[ -n "$LOADED" ] || exit 33
echo "\\"$2\\": $LOADED"
"""
IP = """#!/bin/sh
case "$*" in
"-4 -o address show to 192.0.2.10") echo "2: eth0 inet 192.0.2.10/24" ;;
"-4 route get $ROUTED") ;;
"-4 route get "*) exit 2 ;;
esac
"""
CURRENT, OLD, NONE = (f"0.0.0.0/0==={left}...203.0.113.1===0.0.0.0/0; unrouted;"
                      for left in ("192.0.2.10[198.51.100.10]---192.0.2.1", "192.0.2.99[198.51.100.10]---192.0.2.1", "%any[198.51.100.10]"))


def dispatch(loaded, action="dhcp4-change", routed="203.0.113.*"):
    """Run the hook on a host with the address 192.0.2.10; return the ipsec commands that change something."""
    with tempfile.TemporaryDirectory() as d:
        for name, text in (("ipsec", IPSEC), ("ip", IP.replace('"-4 route get $ROUTED"', f'"-4 route get "{routed}')),
                           ("ega-aws.conf", CONF), ("calls", "")):
            Path(d, name).write_text(text)
            Path(d, name).chmod(0o755)
        script = SCRIPT.read_text().replace("/etc/ipsec.d", d)
        subprocess.run(["bash", "-c", script, "90-ega-ipsec", "eth0", action], check=True,
                       env=dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d, LOADED=loaded))
        return Path(d, "calls").read_text().splitlines()


def reload(conn):
    return ["listen", f"replace {conn}", f"up --asynchronous {conn}"]


class IpsecDispatch(unittest.TestCase):
    def test_late_or_changed_address_reloads_both_connections(self):
        for loaded in (NONE, OLD):
            for action in ("up", "down", "dhcp4-change", "reapply"):
                with self.subTest(loaded=loaded, action=action):
                    self.assertEqual(dispatch(loaded, action), reload("ega-aws-1") + reload("ega-aws-2"))

    def test_only_a_connection_with_a_route_to_its_endpoint_is_reloaded(self):
        self.assertEqual(dispatch(NONE, routed="203.0.113.2"), reload("ega-aws-2"))

    def test_nothing_else_is_touched(self):
        for name, loaded, action in (("current address", CURRENT, "dhcp4-change"), ("not loaded yet", "unknown connection", "up"),
                                     ("pluto stopped", "", "up"), ("other event", NONE, "pre-up")):
            with self.subTest(name):
                self.assertEqual(dispatch(loaded, action), [])
