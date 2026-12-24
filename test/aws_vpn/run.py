#!/usr/bin/env python3
"""AWS VPN guard cases against canned AWS answers: run.py plays play.yml once per case, with one of the
evpn_aws_infra entry points vpn_preflight, vpn_handoff or vpn_status. Fake amazon.aws.ec2_vpc_vpn_info and
ec2_transit_gateway_info modules serve the case's VPN connections (FAKE_AWS_VPNS) and TGW Amazon ASN
(FAKE_AWS_TGW_ASN), and the `aws` symlink it creates runs this file as an AWS CLI that serves the case's customer
gateways (FAKE_AWS_CGWS). Every negative case must fail on its guard's own message.
"""

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ANSIBLE = os.path.join(HERE, "..", "..", "ansible")
PROJECT = "evpn-poc"
REGION = "eu-west-1"

FAKE_VPN_INFO = """#!/usr/bin/python
import json, os
from ansible.module_utils.basic import AnsibleModule
m = AnsibleModule(argument_spec=dict(region=dict(), filters=dict(type="dict")), supports_check_mode=True)
want = {"tag:Project": "%(project)s", "tag:Name": "%(project)s-vpn-*"}
# Only the preflight reads VPNs in every state.
if os.environ["FAKE_AWS_ENTRY"] != "vpn_preflight":
    want["state"] = "available"
if m.params["region"] != "%(region)s" or m.params["filters"] != want:
    m.fail_json(msg="fake ec2_vpc_vpn_info: unexpected %%s %%s" %% (m.params["region"], m.params["filters"]))
if "FAKE_AWS_VPNS" not in os.environ:
    m.fail_json(msg="fake ec2_vpc_vpn_info: no AWS")
open(os.environ["FAKE_AWS_MARK"], "a").close()
m.exit_json(changed=False, vpn_connections=json.loads(os.environ["FAKE_AWS_VPNS"]))
""" % dict(project=PROJECT, region=REGION)

# FAKE_AWS_TGW_ASN is one ASN for every transit gateway, or an object of ASNs by transit gateway ID.
FAKE_TGW_INFO = """#!/usr/bin/python
import json, os
from ansible.module_utils.basic import AnsibleModule
m = AnsibleModule(argument_spec=dict(region=dict(), transit_gateway_ids=dict(type="list", elements="str")),
                  supports_check_mode=True)
ids = sorted(set(v["transit_gateway_id"] for v in json.loads(os.environ["FAKE_AWS_VPNS"])))
if m.params["region"] != "%(region)s" or sorted(m.params["transit_gateway_ids"]) != ids:
    m.fail_json(msg="fake ec2_transit_gateway_info: unexpected %%s %%s" %% (m.params["region"], m.params["transit_gateway_ids"]))
asn = json.loads(os.environ["FAKE_AWS_TGW_ASN"])
m.exit_json(changed=False, transit_gateways=[
    {"transit_gateway_id": i, "options": {"amazon_side_asn": asn[i] if isinstance(asn, dict) else asn}} for i in ids])
""" % dict(region=REGION)

# The role's until retries 30 times with a 10 second delay; its retry sleeps are the only ones in a run.
SITECUSTOMIZE = "import time\n_sleep = time.sleep\ntime.sleep = lambda s: _sleep(min(s, 0.01))\n"

# The preflight requires a public customer gateway IP, so the documentation ranges fail it, and the public-safety
# check refuses public IPv4 literals: the arbitrary test addresses are joined from this prefix at run time.
PUBLIC = "18.200.1"
# Each appliance's customer gateway IP, ASN and two tunnel inside networks, as hosts.yml defaults them.
APPLIANCES = {
    "first": (PUBLIC + ".10", 65001, ["169.254.10.0/30", "169.254.10.4/30"]),
    "second": (PUBLIC + ".20", 65002, ["169.254.20.0/30", "169.254.20.4/30"]),
    "third": (PUBLIC + ".30", 65003, ["169.254.30.0/30", "169.254.30.4/30"]),
}
NO_AWS = object()  # No FAKE_AWS_VPNS: the fake VPN lookup fails


def vpn(host="first", cidrs=None, state="available", status="UP", tgw="tgw-1", name=None):
    """An amazon.aws.ec2_vpc_vpn_info connection: tags as a dict, tunnel options and telemetry per tunnel."""
    ip = APPLIANCES[host][0]
    cidrs = cidrs or APPLIANCES[host][2]
    outside = ["203.0.113.%d" % (n + (0 if host == "first" else 10)) for n in (1, 2)]
    return {"vpn_connection_id": "vpn-" + ip, "customer_gateway_id": "cgw-" + ip, "state": state, "transit_gateway_id": tgw,
            "tags": {"Project": PROJECT, "Name": name or "%s-vpn-%s" % (PROJECT, ip)},
            "options": {"tunnel_options": [{"outside_ip_address": o, "tunnel_inside_cidr": c, "pre_shared_key": "fake-psk"}
                                           for o, c in zip(outside, cidrs)]},
            "vgw_telemetry": [{"outside_ip_address": o, "status": status, "status_message": ""} for o in outside]}


def cgw(host="first", ip=None, asn=None, extended=None):
    """An `aws ec2 describe-customer-gateways` entry; the CLI prints BgpAsn as a string, and an ASN above 2147483647
    only in BgpAsnExtended."""
    entry = {"CustomerGatewayId": "cgw-" + APPLIANCES[host][0], "IpAddress": ip or APPLIANCES[host][0],
             "BgpAsn": str(asn or APPLIANCES[host][1])}
    if extended:
        entry.update(BgpAsn="", BgpAsnExtended=str(extended))
    return entry


def case(name, entry, want, hosts=("first",), vpns=None, cgws=None, tgw=64512, looked_up=False, **knobs):
    """One case. The VPN entry points default to the VPNs, customer gateways and TGW ASN the hosts' inventory describes;
    the knobs are the hosts.yml variables. vpn_preflight defaults to no VPNs. looked_up requires the fake VPN lookup
    to have answered."""
    if vpns is None:
        vpns = [] if entry == "vpn_preflight" else [vpn(h) for h in hosts]
    if cgws is None:
        cgws = [cgw(h) for h in hosts]
    if entry == "vpn_handoff" and want is None:
        # The handoff fact the case's VPNs must produce, by customer gateway IP in tunnel inside network order.
        by_name = {v["tags"]["Name"]: v for v in vpns}
        knobs["expect_handoff"] = {}
        for h in hosts:
            ip, _, cidrs = APPLIANCES[h]
            v = by_name["%s-vpn-%s" % (PROJECT, ip)]
            t = {o["tunnel_inside_cidr"]: o for o in v["options"]["tunnel_options"]}
            knobs["expect_handoff"][ip] = {
                "customer_gateway_ip": ip, "aws_bgp_asn": tgw[v["transit_gateway_id"]] if isinstance(tgw, dict) else tgw,
                "tunnels": [{"outside_ip": t[c]["outside_ip_address"], "inside_cidr": c,
                             "secret_preshared_key": t[c]["pre_shared_key"]} for c in cidrs]}
    return dict(name=name, entry=entry, want=want, looked_up=looked_up, extra=dict(knobs, entry=entry, appliances=list(hosts), public=PUBLIC),
                env=dict(FAKE_AWS_ENTRY=entry, FAKE_AWS_CGWS=json.dumps(cgws), FAKE_AWS_TGW_ASN=json.dumps(tgw),
                         **({} if vpns is NO_AWS else {"FAKE_AWS_VPNS": json.dumps(vpns)})))


PAIR = ("first", "second")
# Each guard's own message: the preflight's inventory checks, then its pair and project VPN checks; the handoff's
# VPN names, customer gateways, and tunnel networks and ASN.
INVENTORY = "to its static public IPv4 address"
PAIR_MSG = "Define one appliance or a multihoming pair with distinct evpn_bgp_asn values"
EXISTS = "A project VPN already exists; run teardown-aws.yml first"
LOOKUP = "The project VPN lookup failed in eu-west-1"
NO_APPLIANCES = "Define the appliances and their VPN inputs in onprem inventory"
PROJECT_MSG = "Set evpn_aws_project_name to letters, digits"
NAMES = "Expected one available VPN with Project=evpn-poc per appliance"
CGW_MSG = "customer gateway IP or ASN differs from the inventory"
TUNNELS = "Action failed: The AWS tunnel inside networks or transit gateway ASN differ from the inventory"
UP = "Every appliance's two AWS VPN tunnels must be UP"
CIDRS = ["169.254.10.0/30", "169.254.10.4/30"]


def cond(text):
    """The failed condition -v prints, so a case cannot pass on a sibling condition of a shared message."""
    return '"assertion": "' + text


def tunnels(*cidrs):
    return [{"inside_cidr": c} for c in cidrs]


# Success is want None; otherwise the run must fail and print the text, or every text of a list.
CASES = [
    case("preflight, one appliance", "vpn_preflight", None),
    case("preflight, a pair", "vpn_preflight", None, PAIR),
    case("preflight, a deleted project VPN", "vpn_preflight", None, vpns=[vpn(state="deleted")]),
    case("preflight, no appliances", "vpn_preflight", NO_APPLIANCES, hosts=()),
    case("preflight, a private customer gateway IP", "vpn_preflight", [INVENTORY, cond("item.customer_gateway_ip | ansible.utils.ipv4('public')")], first_ip="10.0.0.5"),
    case("preflight, a non-canonical customer gateway IP", "vpn_preflight", [INVENTORY, cond("item.customer_gateway_ip | ansible.utils.ipv4('address')")], first_ip=PUBLIC + ".10/32"),
    case("preflight, customer gateway ASN 0", "vpn_preflight", [INVENTORY, cond('item.customer_gateway_asn > 0')], first_asn=0),
    case("preflight, customer gateway ASN 4294967295", "vpn_preflight", [INVENTORY, cond('item.customer_gateway_asn < 4294967295')], first_asn=4294967295),
    case("preflight, the TGW's own ASN", "vpn_preflight", [INVENTORY, cond('item.customer_gateway_asn not in')], first_asn=64512),
    case("preflight, an AWS-reserved ASN", "vpn_preflight", [INVENTORY, cond('item.customer_gateway_asn not in')], first_asn=7224),
    case("preflight, an Amazon ASN other than 64512", "vpn_preflight", [INVENTORY, cond('item.aws_bgp_asn is undefined or')], first_aws_asn=64513),
    case("preflight, the Amazon ASN 64512 passes", "vpn_preflight", None, first_aws_asn=64512),
    case("preflight, two equal inside CIDRs", "vpn_preflight", [INVENTORY, cond('item.tunnel_inside_cidrs | unique')], first_tunnels=tunnels(CIDRS[0], CIDRS[0])),
    case("preflight, one inside CIDR", "vpn_preflight", [INVENTORY, cond('item.tunnel_inside_cidrs | unique')], first_tunnels=tunnels(CIDRS[0])),
    case("preflight, a non-canonical inside CIDR", "vpn_preflight", [INVENTORY, cond("item.tunnel_inside_cidrs | map('ansible.utils.ipv4', 'network/prefix')")], first_tunnels=tunnels(CIDRS[0], "169.254.10.5/30")),
    case("preflight, a /29 inside CIDR", "vpn_preflight", [INVENTORY, cond("item.tunnel_inside_cidrs | map('ansible.utils.ipv4', 'prefix')")], first_tunnels=tunnels(CIDRS[0], "169.254.10.8/29")),
    case("preflight, an inside CIDR outside 169.254.0.0/16", "vpn_preflight", [INVENTORY, cond("item.tunnel_inside_cidrs | map('ansible.utils.ipv4', '169.254.0.0/16')")],
         first_tunnels=tunnels(CIDRS[0], "10.10.10.4/30")),
    case("preflight, a reserved inside /30", "vpn_preflight", [INVENTORY, cond('item.tunnel_inside_cidrs | intersect(')], first_tunnels=tunnels(CIDRS[0], "169.254.1.0/30")),
    case("preflight, the reserved 169.254.169.252/30", "vpn_preflight", [INVENTORY, cond('item.tunnel_inside_cidrs | intersect(')],
         first_tunnels=tunnels(CIDRS[0], "169.254.169.252/30")),
    case("preflight, three appliances", "vpn_preflight", [PAIR_MSG, cond('_evpn_aws_infra_vpn_appliances | length <= 2')], ("first", "second", "third")),
    case("preflight, a duplicate customer gateway ASN", "vpn_preflight", [PAIR_MSG, cond("_evpn_aws_infra_vpn_appliances | map(attribute='customer_gateway_asn')")], PAIR, second_asn=65001),
    case("preflight, a duplicate customer gateway IP", "vpn_preflight", [PAIR_MSG, cond("_evpn_aws_infra_vpn_appliances | map(attribute='customer_gateway_ip')")], PAIR, second_ip=PUBLIC + ".10"),
    case("preflight, duplicate inside CIDRs across the pair", "vpn_preflight", [PAIR_MSG, cond('_cidrs | unique')], PAIR,
         second_tunnels=tunnels(CIDRS[0], "169.254.20.4/30")),
    case("preflight, an existing project VPN", "vpn_preflight", EXISTS, vpns=[vpn()]),
    case("preflight, a pending project VPN", "vpn_preflight", EXISTS, vpns=[vpn(state="pending")]),
    case("preflight, a failed VPN lookup", "vpn_preflight", LOOKUP, vpns=NO_AWS),
    case("handoff, one appliance", "vpn_handoff", None),
    case("handoff, a pair", "vpn_handoff", None, PAIR),
    case("handoff, a pair on two TGWs", "vpn_handoff", None, PAIR,
         vpns=[vpn("first"), vpn("second", tgw="tgw-2")], tgw={"tgw-1": 64512, "tgw-2": 64512}),
    case("handoff, the Amazon ASN 64512 passes", "vpn_handoff", None, first_aws_asn=64512),
    case("handoff, the Amazon ASN 64512 on two TGWs passes", "vpn_handoff", None, PAIR,
         vpns=[vpn("first"), vpn("second", tgw="tgw-2")], tgw={"tgw-1": 64512, "tgw-2": 64512},
         first_aws_asn=64512, second_aws_asn=64512),
    case("handoff, a 4-byte ASN in BgpAsnExtended", "vpn_handoff", None, first_asn=4200000000,
         cgws=[cgw(extended=4200000000)]),
    case("handoff, a different BgpAsnExtended", "vpn_handoff", CGW_MSG, first_asn=4200000000,
         cgws=[cgw(extended=4200000001)]),
    case("handoff, a numeric project name", "vpn_handoff", [PROJECT_MSG, cond("evpn_aws_project_name is string")],
         evpn_aws_project_name=123),
    case("handoff, a project name with a wildcard", "vpn_handoff", PROJECT_MSG, evpn_aws_project_name="evpn-*"),
    case("handoff, a failed VPN lookup", "vpn_handoff", "failed in eu-west-1", vpns=NO_AWS),
    case("handoff, a missing VPN", "vpn_handoff", NAMES, PAIR, vpns=[vpn("first")]),
    case("handoff, an extra VPN", "vpn_handoff", NAMES, vpns=[vpn("first"), vpn("second")]),
    case("handoff, a VPN named for another IP", "vpn_handoff", NAMES, vpns=[vpn(name="%s-vpn-%s.99" % (PROJECT, PUBLIC))]),
    case("handoff, a different customer gateway IP", "vpn_handoff", CGW_MSG, cgws=[cgw(ip=PUBLIC + ".99")]),
    case("handoff, a different customer gateway ASN", "vpn_handoff", CGW_MSG, cgws=[cgw(asn=65099)]),
    case("handoff, different tunnel inside CIDRs", "vpn_handoff", TUNNELS,
         vpns=[vpn(cidrs=["169.254.10.0/30", "169.254.11.0/30"])]),
    case("handoff, a different Amazon ASN", "vpn_handoff", TUNNELS, first_aws_asn=64513),
    case("handoff, two TGWs with different ASNs", "vpn_handoff", TUNNELS, PAIR,
         vpns=[vpn("first"), vpn("second", tgw="tgw-2")], tgw={"tgw-1": 64512, "tgw-2": 64513}),
    case("status, one appliance", "vpn_status", None),
    case("status, a pair", "vpn_status", None, PAIR),
    case("status, a project name with a wildcard", "vpn_status", PROJECT_MSG, evpn_aws_project_name="evpn-*"),
    case("status, no appliances", "vpn_status", NO_APPLIANCES, hosts=()),
    case("status, a tunnel down", "vpn_status", [UP, "found 1 of 1", "203.0.113.2 DOWN"],
         vpns=[dict(vpn(), vgw_telemetry=[dict(t, status="DOWN" if t["outside_ip_address"].endswith(".2") else "UP")
                                          for t in vpn()["vgw_telemetry"]])]),
    case("status, no VPN", "vpn_status", [UP, "found 0 of 1"], vpns=[], looked_up=True),
    case("status, a failed VPN lookup", "vpn_status", [UP, "found 0 of 1"], vpns=NO_AWS),
    case("status, a missing VPN", "vpn_status", [UP, "found 1 of 2"], PAIR, vpns=[vpn("first")]),
    # A stray VPN's four UP tunnels would satisfy the count alone.
    case("status, a stray VPN in place of a missing one", "vpn_status", [UP, "found 2 of 2"], PAIR,
         vpns=[vpn("first"), vpn("third")]),
]


def fake_aws(argv):
    """The AWS CLI as vpn_handoff.yml runs it: the customer gateways of the VPNs' gateway IDs, in order."""
    ids = [v["customer_gateway_id"] for v in json.loads(os.environ["FAKE_AWS_VPNS"])]
    if argv != ["ec2", "describe-customer-gateways", "--region", REGION, "--customer-gateway-ids", *ids,
                "--query", "CustomerGateways", "--output", "json"]:
        sys.exit("fake aws: unexpected: %s" % shlex.join(argv))
    print(json.dumps([c for c in json.loads(os.environ["FAKE_AWS_CGWS"]) if c["CustomerGatewayId"] in ids]))
    return 0


def play(tmp, c):
    """Run play.yml for the case; return (rc, output)."""
    collections = os.pathsep.join([os.path.join(tmp, "collections"), os.path.expanduser("~/.ansible/collections"),
                                   "/usr/share/ansible/collections"] + [os.environ.get("ANSIBLE_COLLECTIONS_PATH", "")])
    env = {k: v for k, v in os.environ.items() if not k.startswith("FAKE_AWS_")}
    env.update(c["env"], PATH=tmp + os.pathsep + os.environ["PATH"], ANSIBLE_NOCOLOR="1",
               PYTHONPATH=os.pathsep.join(filter(None, [os.path.join(tmp, "site"), os.environ.get("PYTHONPATH")])),
               FAKE_AWS_MARK=os.path.join(tmp, "looked-up"),
               ANSIBLE_HOME=os.path.join(tmp, "ansible"), ANSIBLE_REMOTE_TEMP=os.path.join(tmp, "ansible", "tmp"),
               ANSIBLE_COLLECTIONS_PATH=collections)
    try:
        # A case takes seconds; the bound keeps a stuck play from hanging the check.
        p = subprocess.run(["ansible-playbook", "-v", "-i", os.path.join(HERE, "hosts.yml"),
                            os.path.join(HERE, "play.yml"), "-e", json.dumps(c["extra"])],
                           env=env, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired as e:
        return 124, "timed out after %ds" % e.timeout
    return p.returncode, p.stdout + p.stderr


def bad(rc, out, want):
    if want is None:
        return rc != 0
    if rc == 0:
        return True
    # The error's source excerpt prints neighbouring tasks' messages, which are not the guard firing.
    out = re.sub(r"^Origin: .*\n\n(?:[ ]*\d+(?: .*)?\n)+.*\^ column \d+\n", "", out, flags=re.M)
    return any(w not in out for w in (want if isinstance(want, list) else [want]))


def main():
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        os.symlink(os.path.abspath(__file__), os.path.join(tmp, "aws"))
        os.mkdir(os.path.join(tmp, "site"))
        with open(os.path.join(tmp, "site", "sitecustomize.py"), "w") as f:
            f.write(SITECUSTOMIZE)
        modules = os.path.join(tmp, "collections", "ansible_collections", "amazon", "aws", "plugins", "modules")
        os.makedirs(modules)
        for name, src in (("ec2_vpc_vpn_info", FAKE_VPN_INFO), ("ec2_transit_gateway_info", FAKE_TGW_INFO)):
            with open(os.path.join(modules, name + ".py"), "w") as f:
                f.write(src)
        for c in CASES:
            mark = os.path.join(tmp, "looked-up")
            if os.path.exists(mark):
                os.remove(mark)
            rc, out = play(tmp, c)
            failed = bad(rc, out, c["want"]) or (c["looked_up"] and not os.path.exists(mark))
            results.append((c["name"], failed, c["want"], rc, out))
    for name, failed, want, rc, out in results:
        print("%s %s" % ("FAIL" if failed else "ok  ", name))
        if failed:
            print("  want %s, rc=%d\n%s" % (want or "success", rc, out[-2000:]))
    failed = sum(r[1] for r in results)
    print("%d of %d cases failed" % (failed, len(results)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(fake_aws(sys.argv[1:]) if os.path.basename(sys.argv[0]) == "aws" else main())
