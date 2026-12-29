"""The AWS connections must be loaded again when the uplink's address is late or changes, and left alone otherwise."""

import fcntl
import os
import re
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "ansible/roles/evpn_onprem_appliance/files/nm-dispatch-ipsec.sh"
CONF = "conn ega-aws-1\n    right=203.0.113.1\n    rightid=203.0.113.1\nconn ega-aws-2\n    right=203.0.113.2\n"
IPSEC = """#!/bin/sh
[ "$1" = connectionstatus ] || { echo "$*" >> "$D/calls"; [ "$1" != "$FAIL" ] || exit 1; exit; }
# whack exits 21 for a connection pluto does not know.
[ "$2" != "$UNKNOWN" ] || { echo "$LOADED"; exit 21; }
[ -z "$STATUS_RC" ] || exit "$STATUS_RC"
[ -n "$LOADED" ] || exit 33
echo "\\"$2\\": $LOADED"
"""
# Libreswan takes its address from the first default route, not from the route to the endpoint: a host can have a more
# specific route to AWS (any source) and the loaded address still be the right one.
IP = """#!/bin/sh
case "$*" in
"-4 route show default table main") echo "$ROUTES" ;;
"-4 -o route get 192.0.2.1") echo "192.0.2.1 dev eth0 $TABLE src 192.0.2.10 uid 0" ;;
"-4 -o route get 10.9.9.1") echo "10.9.9.1 dev eth1 src 10.9.9.5 uid 0" ;;
"-4 -o route get 169.254.0.1") echo "169.254.0.1 dev ipsec1 src 169.254.0.2 uid 0" ;;
"-4 route get $ROUTED") echo "203.0.113.1 via 10.9.9.1 dev eth1 src 10.9.9.5" ;;
"-4 route get "*) exit 2 ;;
esac
"""
DEFAULT = "default via 192.0.2.1 dev eth0 proto dhcp src 192.0.2.10 metric 100\ndefault via 10.9.9.1 dev eth1 proto dhcp metric 200"
CURRENT, OLD, NONE, PORT, OLDPORT, ODD = (f"0.0.0.0/0==={left}...203.0.113.1===0.0.0.0/0; unrouted;"
                                          for left in ("192.0.2.10[198.51.100.10]---192.0.2.1", "192.0.2.99[198.51.100.10]---192.0.2.1", "%any[198.51.100.10]",
                                                       "192.0.2.10:4500[198.51.100.10]---192.0.2.1", "192.0.2.99:4500[198.51.100.10]---192.0.2.1",
                                                       "<address>"))


def dispatch(loaded, action="dhcp4-change", routed="203.0.113.*", unknown="", socket=True, locked=False, routes=DEFAULT, table="", status_rc="", hook=True, log=None, fail=""):
    """Run the hook on a host whose default route has the source address 192.0.2.10; return the ipsec commands that change something."""
    with tempfile.TemporaryDirectory() as d:
        for name, text in (("ipsec", IPSEC), ("ip", IP.replace('"-4 route get $ROUTED"', f'"-4 route get "{routed}')),
                           ("logger", '#!/bin/sh\necho "$*" >> "$D/log"\n'), ("ega-aws.conf", CONF), ("ega-aws.lock", ""), ("pluto.ctl", ""), ("calls", ""), ("log", ""), ("hook", "")):
            Path(d, name).write_text(text)
            Path(d, name).chmod(0o755)
        if not socket:
            Path(d, "pluto.ctl").unlink()
        if not hook:  # A teardown removed the hook file while this run waited for the lock.
            Path(d, "hook").unlink()
        script = SCRIPT.read_text().replace("/etc/ipsec.d", d).replace("/run/pluto", d).replace("flock -w 10", "flock -w 1")
        with open(Path(d, "ega-aws.lock")) as lock:
            if locked:  # The deploy handler replacing the tunnels.
                fcntl.flock(lock, fcntl.LOCK_EX)
            subprocess.run(["bash", "-c", script, str(Path(d, "hook")), "eth0", action], check=True,
                           env=dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d, LOADED=loaded, UNKNOWN=unknown, ROUTES=routes, TABLE=table, STATUS_RC=status_rc, FAIL=fail), timeout=60)
        if log is not None:
            log.extend(Path(d, "log").read_text().splitlines())
        return Path(d, "calls").read_text().splitlines()


def reload(conn):
    return ["listen", f"replace {conn}", f"up --asynchronous {conn}"]


class IpsecDispatch(unittest.TestCase):
    def test_late_or_changed_address_reloads_both_connections(self):
        for loaded in (NONE, OLD):
            for action in ("up", "down", "dhcp4-change", "reapply"):
                with self.subTest(loaded=loaded, action=action):
                    self.assertEqual(dispatch(loaded, action), reload("ega-aws-1") + reload("ega-aws-2"))

    def test_the_hook_runs_after_the_hooks_that_set_up_the_overlay(self):
        # NetworkManager runs these one at a time by name, and this one can wait on pluto for over a minute.
        tasks = SCRIPT.parents[1] / "tasks"
        names = re.findall(r"dispatcher\.d/(\d\d-\S+)", (tasks / "nm_networking.yml").read_text())
        hook = re.search(r"dispatcher\.d/(\S+ipsec)", (tasks / "ipsec.yml").read_text()).group(1)
        self.assertTrue(names)
        self.assertGreater(hook, max(names))

    def test_only_a_connection_with_a_route_to_its_endpoint_is_reloaded(self):
        self.assertEqual(dispatch(NONE, routed="203.0.113.2"), reload("ega-aws-2"))

    def test_the_loaded_address_is_compared_with_the_default_route_not_the_route_to_aws(self):
        # The route to the endpoint (source 10.9.9.5) differs from the loaded address, which is the default route's.
        self.assertEqual(dispatch(CURRENT), [])
        self.assertEqual(dispatch(OLD), reload("ega-aws-1") + reload("ega-aws-2"))

    def test_default_routes_over_ipsec_links_are_skipped(self):
        routes = "default via 169.254.0.1 dev ipsec1 metric 20\n" + DEFAULT
        self.assertEqual(dispatch(CURRENT, routes=routes), [])

    def test_the_first_default_route_decides(self):
        # The second default route's gateway is on another interface and answers with another source address (10.9.9.5):
        # only the first route counts, so the address 192.0.2.10 loaded now is the right one. The second route decides
        # nothing, and the reverse order takes the second route's source and reloads.
        self.assertEqual(dispatch(CURRENT), [])
        second_first = "\n".join(reversed(DEFAULT.split("\n")))
        self.assertEqual(dispatch(CURRENT, routes=second_first), reload("ega-aws-1") + reload("ega-aws-2"))

    def test_a_connection_that_is_unoriented_is_reloaded(self):
        self.assertEqual(dispatch(CURRENT + " host: unoriented;"), reload("ega-aws-1") + reload("ega-aws-2"))

    def test_a_connection_pluto_does_not_know_leaves_the_other_to_be_checked(self):
        self.assertEqual(dispatch(NONE, unknown="ega-aws-1"), reload("ega-aws-2"))

    def test_nothing_else_is_touched(self):
        for name, kwargs in (("current address", dict(loaded=CURRENT)), ("not loaded yet", dict(loaded="", unknown="ega-aws-1")),
                             ("pluto stopped", dict(loaded=NONE, socket=False)),
                             ("no default route", dict(loaded=NONE, routes="")),
                             ("first default route without a gateway", dict(loaded=NONE, routes="default dev ppp0 scope link metric 50\n" + DEFAULT)), ("the loaded address with its port", dict(loaded=PORT)), ("a form not understood", dict(loaded=ODD)), ("hook removed while waiting", dict(loaded=NONE, hook=False)),
                             ("a route to the gateway from another table", dict(loaded=NONE, table="table 100")), ("other event", dict(loaded=NONE, action="pre-up")),
                             ("deploy replacing the tunnels", dict(loaded=NONE, locked=True))):
            with self.subTest(name):
                self.assertEqual(dispatch(**{"action": "dhcp4-change", **kwargs}), [])

    def test_a_changed_address_with_a_port_is_reloaded(self):
        self.assertEqual(dispatch(OLDPORT), reload("ega-aws-1") + reload("ega-aws-2"))

    def test_a_status_that_cannot_be_read_is_logged_unless_the_connection_is_unknown(self):
        log = []
        self.assertEqual(dispatch(NONE, status_rc="124", log=log), [])
        self.assertEqual(len([line for line in log if "cannot read" in line]), 2)
        log = []
        dispatch(NONE, unknown="ega-aws-1", log=log)
        self.assertFalse([line for line in log if "cannot read" in line])
        log = []
        dispatch(ODD, log=log)
        self.assertIn("form not understood", log[0])

    def test_a_failed_load_is_logged_and_the_other_connection_still_checked(self):
        log = []
        self.assertEqual(dispatch(NONE, fail="replace", log=log), ["listen", "replace ega-aws-1", "listen", "replace ega-aws-2"])
        self.assertEqual(len([line for line in log if line.endswith("again failed")]), 2)
