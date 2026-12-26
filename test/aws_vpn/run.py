#!/usr/bin/env python3
"""Play evpn_aws_infra's VPN preflight, handoff and status against canned AWS answers. A valid pair must pass, each case
that breaks one thing in it must fail at the task that guards against it, and no output may show a tunnel key."""

import concurrent.futures
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
KEY = "TEST_ONLY_TUNNEL_KEY"
# Stands in for both lookups. Like AWS, it leaves VPNs in other states out only when asked to.
MODULE = """#!/usr/bin/python
import json, os
from ansible.module_utils.basic import AnsibleModule
m = AnsibleModule(argument_spec=dict(region=dict(), filters=dict(type="dict"), transit_gateway_ids=dict(type="list")))
aws, state = json.loads(os.environ["FAKE_AWS"]), (m.params["filters"] or {}).get("state")
m.exit_json(**(dict(transit_gateways=aws["tgws"]) if m.params["transit_gateway_ids"] else
               dict(vpn_connections=[v for v in aws["vpns"] if state in (None, v["state"])])))
"""
IPS = ("8.8.8.8", "8.8.4.4")  # public-safe: ok (the preflight wants public addresses; never contacted)


def valid():
    """A provisioned pair: its inventory, and AWS's answers, which still list a deleted VPN for a while."""
    cidrs = [["169.254.%d.%d/30" % (n, tunnel) for tunnel in (0, 4)] for n in (10, 20)]
    vpns = [{"customer_gateway_id": "cgw-%d" % n, "transit_gateway_id": "tgw-1", "state": "available", "tags": {"Name": "evpn-poc-vpn-" + ip},
             "options": {"tunnel_options": [{"outside_ip_address": "203.0.113.%d%d" % (n, t), "tunnel_inside_cidr": cidr,
                                             "pre_shared_key": KEY} for t, cidr in enumerate(cidrs[n])]},
             "vgw_telemetry": [{"outside_ip_address": "203.0.113.%d%d" % (n, t), "status": "UP"} for t in (0, 1)]}
            for n, ip in enumerate(IPS)]
    return {"project": "evpn-poc", "vpns": vpns + [dict(vpns[0], state="deleted")],
            "tgws": [{"transit_gateway_id": "tgw-1", "options": {"amazon_side_asn": 64512}}],
            "cgws": [{"CustomerGatewayId": "cgw-%d" % n, "IpAddress": ip, "BgpAsn": str(65001 + n)} for n, ip in enumerate(IPS)],
            "onprem": [{"evpn_aws_vpn_customer_gateway_ip": ip, "evpn_bgp_asn": 65001 + n,
                        "evpn_aws_vpn_tunnels": [{"inside_cidr": cidr} for cidr in cidrs[n]]} for n, ip in enumerate(IPS)]}


INPUTS = "Validate each appliance's customer gateway and tunnel inside networks"
PAIR = "Require one appliance or a pair with distinct customer gateways, ASNs and inside networks"
NAMES = "Require exactly one available VPN per appliance and no others"
GATEWAY = "Require each appliance's customer gateway IP and ASN to match AWS"
TUNNELS = "Require the configured tunnel networks and AWS ASN to match the handoff"
STATUS = "Report unhealthy AWS VPN tunnel states"
# Entry point, what is wrong, the task that must fail, and the values to change in valid(), by path.
CASES = [
    ("preflight", "", None, {"vpns.0.state": "deleted", "vpns.1.state": "deleted"}),
    ("preflight", "private customer gateway IP", INPUTS, {"onprem.1.evpn_aws_vpn_customer_gateway_ip": "10.0.0.5"}),
    ("preflight", "ASN of the transit gateway", INPUTS, {"onprem.1.evpn_bgp_asn": 64512}),
    ("preflight", "inside network that AWS reserves", INPUTS, {"onprem.1.evpn_aws_vpn_tunnels.1.inside_cidr": "169.254.5.0/30"}),
    ("preflight", "shared customer gateway IP", PAIR, {"onprem.1.evpn_aws_vpn_customer_gateway_ip": IPS[0]}),
    ("preflight", "shared ASN", PAIR, {"onprem.1.evpn_bgp_asn": 65001}),
    ("preflight", "shared inside network", PAIR, {"onprem.1.evpn_aws_vpn_tunnels.1.inside_cidr": "169.254.10.4/30"}),
    ("preflight", "VPN left from an earlier run", "Require teardown before reprovisioning a project VPN",
     {"vpns.0.state": "deleted", "vpns.1.state": "pending"}),
    ("preflight", "failed lookup", "Report the hidden VPN preflight failure", {"vpns": None}),
    ("handoff", "", None, {}),
    ("handoff", "", None, {"onprem.1.evpn_bgp_asn": 4200000000, "cgws.1.BgpAsn": "", "cgws.1.BgpAsnExtended": "4200000000"}),
    ("handoff", "wildcard in the project name", "Validate the project name used in AWS tag filters", {"project": "evpn-*"}),
    ("handoff", "missing VPN", NAMES, {"vpns.1.state": "deleted"}),
    ("handoff", "different customer gateway IP", GATEWAY, {"cgws.1.IpAddress": "192.0.2.1"}),
    ("handoff", "different customer gateway ASN", GATEWAY, {"cgws.1.BgpAsn": "65099"}),
    ("handoff", "different inside network", TUNNELS, {"vpns.1.options.tunnel_options.1.tunnel_inside_cidr": "169.254.30.0/30"}),
    ("handoff", "different AWS ASN", TUNNELS, {"onprem.1.evpn_aws_vpn_bgp_asn": 64513}),
    ("handoff", "failed lookup", "Report the hidden VPN lookup failure", {"vpns": None}),
    ("status", "", None, {}),
    ("status", "tunnel down", STATUS, {"vpns.1.vgw_telemetry.1.status": "DOWN"}),
    ("status", "stray VPN in place of a missing one", STATUS, {"vpns.1.tags.Name": "evpn-poc-vpn-192.0.2.1"}),
]


def play(tmp, entry, changes):
    """Play the entry point on valid() with the changes; return the last failed task, or None, and the output."""
    data = valid()
    for path, value in changes.items():
        *parents, key = [int(p) if p.isdigit() else p for p in path.split(".")]
        target = data
        for parent in parents:
            target = target[parent]
        target[key] = value
    # Every appliance's tunnels in inventory order; only the passing cases compare it.
    handoff = {ip: {"customer_gateway_ip": ip, "aws_bgp_asn": 64512, "tunnels": [
        {"outside_ip": t["outside_ip_address"], "inside_cidr": t["tunnel_inside_cidr"], "secret_preshared_key": KEY}
        for t in vpn["options"]["tunnel_options"]]} for ip, vpn in zip(IPS, valid()["vpns"])}
    with tempfile.NamedTemporaryFile("w", suffix=".json", dir=tmp) as inventory:
        json.dump({"onprem": {"hosts": {"appliance-%d" % n: host for n, host in enumerate(data["onprem"])}}}, inventory)
        inventory.flush()
        result = subprocess.run(
            ["ansible-playbook", "-v", "-i", inventory.name, str(HERE / "play.yml"), "-e", json.dumps(
                {"entry": "vpn_" + entry, "evpn_aws_project_name": data["project"], "handoff": handoff})],
            env=dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"], ANSIBLE_NOCOLOR="1", ANSIBLE_ROLES_PATH=tmp,
                     ANSIBLE_COLLECTIONS_PATH=os.pathsep.join([tmp, os.path.expanduser("~/.ansible/collections"),
                                                               "/usr/share/ansible/collections"]),
                     FAKE_AWS=json.dumps(data), FAKE_CGWS=json.dumps(data["cgws"])), capture_output=True, text=True)
    task = failed = None
    for line in result.stdout.splitlines():
        if line.startswith("TASK ["):
            task = line.split(" : ", 1)[-1].split("]", 1)[0]
        elif line.startswith(("fatal: ", "failed: ")):
            failed = task
    return (failed or "none") if result.returncode else None, result.stdout + result.stderr


def main():
    with tempfile.TemporaryDirectory() as tmp:
        modules = Path(tmp, "ansible_collections/amazon/aws/plugins/modules")
        modules.mkdir(parents=True)
        for name in ("ec2_vpc_vpn_info", "ec2_transit_gateway_info"):
            (modules / (name + ".py")).write_text(MODULE)
        Path(tmp, "aws").write_text('#!/bin/sh\nprintf %s "$FAKE_CGWS"\n')
        Path(tmp, "aws").chmod(0o755)
        shutil.copytree(HERE.parents[1] / "ansible/roles/evpn_aws_infra", Path(tmp, "evpn_aws_infra"))
        status = Path(tmp, "evpn_aws_infra/tasks/vpn_status.yml")
        status.write_text(re.sub("(retries|delay): .*", r"\1: 1", status.read_text()))
        with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda case: play(tmp, case[0], case[3]), CASES))
    failures = 0
    for (entry, wrong, want, _), (failed, output) in zip(CASES, results):
        ok = failed == want and KEY not in output
        failures += not ok
        print("%s %s: %s" % ("ok  " if ok else "FAIL", entry, wrong or "valid"))
        if not ok:
            print("  failed task: %s, want: %s\n%s" % (failed, want, output[-3000:]))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
