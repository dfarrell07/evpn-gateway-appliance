#!/usr/bin/env python3
"""AWS VPN guard cases against canned AWS answers: run.py plays play.yml once per case, with one of the
evpn_aws_infra entry points validate, vpn_preflight, vpn_handoff, vpn_status, vpn, teardown_vpn, teardown or main. Fake
amazon.aws.ec2_vpc_vpn_info and ec2_transit_gateway_info modules serve the case's VPN connections (FAKE_AWS_VPNS) and
TGW Amazon ASN (FAKE_AWS_TGW_ASN), and the `aws` symlink it creates runs this file as an AWS CLI that serves the case's
customer gateways (FAKE_AWS_CGWS) or, for provisioning and teardown, its scripted answers (FAKE_AWS_CLI). Every negative
case must fail on its guard's own message, and no case may print a preshared key.
"""

import concurrent.futures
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
# Only the preflight and the teardown read VPNs in every state.
if os.environ["FAKE_AWS_ENTRY"] in ("vpn_handoff", "vpn_status"):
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

# Deletes a VPN by ID, except the one in FAKE_AWS_STUCK, and logs the delete with the AWS CLI's calls.
FAKE_VPN = """#!/usr/bin/python
import json, os
from ansible.module_utils.basic import AnsibleModule
m = AnsibleModule(argument_spec=dict(region=dict(), vpn_connection_id=dict(), state=dict(choices=["absent"])))
if m.params["region"] != "%(region)s":
    m.fail_json(msg="fake ec2_vpc_vpn: unexpected %%s" %% m.params["region"])
with open(os.environ["FAKE_AWS_CALLS"], "a") as f:
    f.write(json.dumps(["ec2_vpc_vpn", m.params["state"], m.params["vpn_connection_id"]]) + "\\n")
if m.params["vpn_connection_id"] == os.environ.get("FAKE_AWS_STUCK"):
    m.fail_json(msg="Failed to delete the VPN connection: " + m.params["vpn_connection_id"])
m.exit_json(changed=True, vpn_connection=dict(options=dict(tunnel_options=[dict(pre_shared_key="fake-psk")])))
""" % dict(region=REGION)

# The role's until retries wait 10 seconds each; its retry sleeps are the only ones in a run.
# Only main.yml's waits for SSH on the EC2 routers call create_connection; the fake routers accept every connection.
SITECUSTOMIZE = """import socket, time
_sleep = time.sleep
time.sleep = lambda s: _sleep(min(s, 0.01))
socket.create_connection = lambda *a, **kw: socket.socketpair()[0]
"""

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


# The tunnel options AWS must have applied, as `aws ec2 describe-vpn-connections` with the role's query prints them.
PINNED = dict(
    IKEVersions=[{"Value": "ikev2"}],
    Phase1EncryptionAlgorithms=[{"Value": "AES256-GCM-16"}], Phase2EncryptionAlgorithms=[{"Value": "AES256-GCM-16"}],
    Phase1IntegrityAlgorithms=[{"Value": "SHA2-256"}], Phase2IntegrityAlgorithms=[{"Value": "SHA2-256"}],
    Phase1DHGroupNumbers=[{"Value": 14}], Phase2DHGroupNumbers=[{"Value": 14}],
    Phase1LifetimeSeconds=28800, Phase2LifetimeSeconds=3600, RekeyMarginTimeSeconds=270, RekeyFuzzPercentage=100,
    DPDTimeoutSeconds=40, DPDTimeoutAction="clear", StartupAction="add")


def readback(state="available", count=2, **second):
    """The first appliance's VPN as AWS created it, with `count` tunnels and the `second` options on the last one."""
    options = [dict(PINNED, TunnelInsideCidr=c, OutsideIpAddress="203.0.113.%d" % n)
               for n, c in enumerate(APPLIANCES["first"][2][:count], 1)]
    options[-1].update(second)
    return {"State": state, "TunnelOptions": options}


def compact(value):
    """JSON in one form, without spaces, so that a wanted call can hold it as one word."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def error(code, text=""):
    """An AWS CLI failure, as a scripted answer."""
    return "An error occurred (%s) when calling the operation: %s" % (code, text)


def provision(name, want, vpn=None, route="", cgw=("available",), **kw):
    """A vpn.yml case: the first appliance's customer gateway, VPN and VTEP route, with the facts main.yml sets before it."""
    ip, asn, cidrs = APPLIANCES["first"]
    return case("provision, " + name, "vpn", want, cli={
        "create-customer-gateway": ["cgw-1"], "describe-customer-gateways": cgw, "create-vpn-connection": ["vpn-1"],
        "describe-vpn-connections": vpn or [readback()], "create-route": [route]},
        _evpn_aws_infra_region=REGION, _evpn_aws_infra_tgw={"stdout": "tgw-1"}, _evpn_aws_infra_infra_rt={"stdout": "rtb-1"},
        _evpn_aws_infra_onprem_prefixes=["192.0.2.1/32"], _evpn_aws_infra_vpn_appliances=[
            {"customer_gateway_ip": ip, "customer_gateway_asn": asn, "tunnel_inside_cidrs": cidrs}], **kw)


def main_case(name, want, port=51820, admin="192.0.2.0/24", cli=None, calls=(), **knobs):
    """A WireGuard main.yml case that, unless given AWS answers, must fail before any AWS call."""
    return case("main, " + name, "main", want, cli=cli or {}, calls=calls, evpn_transport_type="wireguard", evpn_aws_ami="ami-1",
                evpn_aws_admin_cidr=admin, **({} if port is None else {"evpn_wireguard_port": port}), **knobs)


def router_case(name, want, routes=("",), rules=("",), eni="eni-1", **knobs):
    """A main.yml case that reaches AWS; routes, rules and eni answer its create-route calls, its security group rules, first
    the Infra group's, and its lookup of the Infra router's network interface."""
    done = ["modify-vpc-attribute", "modify-subnet-attribute", "attach-internet-gateway", "modify-instance-attribute", "wait",
            "create-transit-gateway-route"]
    ids = ["create-vpc", "create-subnet", "create-internet-gateway", "describe-route-tables", "create-transit-gateway",
           "create-transit-gateway-vpc-attachment", "run-instances", "describe-transit-gateway-route-tables"]
    states = ["describe-transit-gateways", "describe-transit-gateway-vpc-attachments"]
    return main_case(name, want, calls=None, **knobs, cli=dict(
        {c: [""] for c in done} | {c: ["id-1"] for c in ids} | {c: ["available"] for c in states},
        **{"create-route": routes, "authorize-security-group-ingress": rules, "create-security-group": ["sg-1", "sg-2"],
           "describe-instances": ["203.0.113.1 10.100.1.10", "203.0.113.2 10.200.1.10", eni]}))


def admin_case(cidr, want=None, **knobs):
    """A validate.yml case for the CIDR allowed to reach the routers' SSH and WireGuard ports."""
    return case("validate, admin CIDR %r%s" % (cidr, ", opt-in %(evpn_aws_allow_open_admin_cidr)r" % knobs if knobs else ""), "validate", want, evpn_aws_admin_cidr=cidr,
                evpn_transport_type="wireguard", evpn_wireguard_port=51820, **knobs)


def case(name, entry, want, hosts=("first",), vpns=None, cgws=None, tgw=64512, looked_up=False, cli=None, calls=None, stuck="",
         **knobs):
    """One case. The VPN entry points default to the VPNs, customer gateways and TGW ASN the hosts' inventory describes;
    the knobs are the hosts.yml variables. The other entry points default to no VPNs. looked_up requires the fake VPN lookup
    to have answered. cli scripts the AWS CLI's answers per subcommand; calls are the AWS calls the run must make, in
    order, each as words of the call; stuck is the VPN ID whose delete fails."""
    if vpns is None:
        vpns = [vpn(h) for h in hosts] if entry in ("vpn_handoff", "vpn_status") else []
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
    return dict(name=name, entry=entry, want=want, looked_up=looked_up, calls=calls, extra=dict(knobs, entry=entry, appliances=list(hosts), public=PUBLIC),
                env=dict(FAKE_AWS_ENTRY=entry, FAKE_AWS_CGWS=json.dumps(cgws), FAKE_AWS_TGW_ASN=json.dumps(tgw),
                         FAKE_AWS_STUCK=stuck, **({} if cli is None else {"FAKE_AWS_CLI": json.dumps(cli)}),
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
BOTH = "AWS did not return both requested VPN tunnels"
PINS = "AWS did not apply the requested VPN tunnel options"
ADMIN = "Set evpn_aws_admin_cidr to an IPv4 network with a prefix length above 0, or evpn_aws_allow_open_admin_cidr"
DENIED = error("UnauthorizedOperation")
REQUESTED = {"StaticRoutesOnly": False, "TunnelOptions": [dict(PINNED, TunnelInsideCidr=c) for c in APPLIANCES["first"][2]]}
CREATED = ["create-customer-gateway", "describe-customer-gateways cgw-1", "describe-customer-gateways cgw-1",
           "create-vpn-connection cgw-1 tgw-1 " + compact(REQUESTED), *["describe-vpn-connections vpn-1"] * 3, "create-route 192.0.2.1/32 tgw-1"]
VPN_IDS = ["vpn-%s.10" % PUBLIC, "vpn-%s.20" % PUBLIC]
FIND_CGWS = "describe-customer-gateways Name=tag:Project,Values=evpn-poc Name=tag:Name,Values=evpn-poc-cgw-*"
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
    provision("a slow customer gateway and VPN", None, cgw=["pending", "available"],
              vpn=[error("InvalidVpnConnectionID.NotFound"), readback("pending"), readback()], calls=CREATED),
    # The per-tunnel check passes on the one tunnel there is.
    provision("one tunnel", BOTH, vpn=[readback(count=1)]),
    provision("a weaker cipher also allowed", [PINS, cond("item | dict2items")],
              vpn=[readback(Phase2EncryptionAlgorithms=[{"Value": "AES256-GCM-16"}, {"Value": "AES128"}])]),
    provision("a tunnel without an outside address", [PINS, cond("item.OutsideIpAddress")], vpn=[readback(OutsideIpAddress="")]),
    provision("a refused VTEP route", "UnauthorizedOperation", route=DENIED),
    case("teardown, slow VPN and customer gateway deletes", "teardown_vpn", None, vpns=[vpn("first"), vpn("second", state="deleting")],
         cli={"describe-transit-gateway-attachments": [error("RequestLimitExceeded"), ["tgw-attach-1"], []],
              "describe-customer-gateways": [["cgw-1", "cgw-2"]],
              "delete-customer-gateway": [error("IncorrectState", "The customer gateway is in use."), error("RequestLimitExceeded"), ""]},
         calls=["ec2_vpc_vpn absent " + VPN_IDS[0],
                *["describe-transit-gateway-attachments Name=resource-id,Values=" + ",".join(VPN_IDS)] * 3, FIND_CGWS,
                *["delete-customer-gateway cgw-1"] * 3, "delete-customer-gateway cgw-2"]),
    case("teardown, no VPN or customer gateway", "teardown_vpn", None, cli={"describe-customer-gateways": [[]]}, calls=[FIND_CGWS]),
    case("teardown, a refused customer gateway delete", "teardown_vpn", "UnauthorizedOperation",
         cli={"describe-customer-gateways": [["cgw-1"]], "delete-customer-gateway": [DENIED]},
         calls=[FIND_CGWS, "delete-customer-gateway cgw-1"]),
    case("teardown, a VPN that cannot be deleted", "teardown",
         "Delete project VPN connections failed in eu-west-1 (Failed to delete the VPN connection: %s)" % VPN_IDS[0],
         vpns=[vpn()], stuck=VPN_IDS[0], calls=["ec2_vpc_vpn absent " + VPN_IDS[0]]),
    case("teardown, a project name with a wildcard", "teardown", PROJECT_MSG, evpn_aws_project_name="evpn-*", calls=[]),
    main_case("WireGuard without its port", "WireGuard requires evpn_wireguard_port", port=None),
    main_case("no admin CIDR", ADMIN, admin=""),
    main_case("an open admin CIDR", ADMIN, admin="0.0.0.0/0"),
    # AWS accepts host bits.
    *[admin_case(c) for c in ("192.0.2.200/32", "192.0.2.0/24", "192.0.2.200/24")],
    # AWS refuses an address without a prefix length.
    *[admin_case(c, ADMIN) for c in ("192.0.2.200/0", "192.0.2.200", "192.0.2.300/32", "192.0.2.0/33", "10/8", "2001:db8::/32", "any")],
    *[admin_case(c, evpn_aws_allow_open_admin_cidr=True) for c in ("", "0.0.0.0/0")],
    # -e name=value gives a string, and "false" is a true one.
    admin_case("0.0.0.0/0", ADMIN, evpn_aws_allow_open_admin_cidr="false"),
    admin_case("192.0.2.0/24", evpn_aws_allow_open_admin_cidr="false"),
    # Teardown would refuse the name, so nothing may be created under it.
    main_case("a project name with a wildcard", PROJECT_MSG, evpn_aws_project_name="evpn-*"),
    # The appliances' rules are the same, and AWS refuses a repeated one.
    router_case("two appliances with one VTEP address", None, hosts=PAIR, second_bgp_ip="192.0.2.1"),
    # Each group's first rule, so a later accepted one cannot hide it.
    router_case("a refused Infra SSH rule", "UnauthorizedOperation", rules=[DENIED, ""]),
    router_case("a refused Workload SSH rule", "UnauthorizedOperation", rules=[*[""] * 5, DENIED, ""]),
    router_case("a refused VTEP route to the Infra router", "UnauthorizedOperation", routes=[*[""] * 5, DENIED]),
    router_case("a failed lookup of the Infra router's interface", "UnauthorizedOperation", eni=DENIED),
]


def scripted_aws(argv, answers):
    """An AWS CLI that logs its call and gives the subcommand's next answer; the last one repeats. Like AWS, it refuses a
    security group rule the group already has."""
    call = [compact(json.loads(a)) if a.startswith("{") else a for a in argv[1:]]
    with open(os.environ["FAKE_AWS_CALLS"], "a+") as f:
        f.seek(0)
        before = [json.loads(line) for line in f]
        f.write(json.dumps(call) + "\n")
    n = sum(c[0] == argv[1] for c in before)
    if argv[0] != "ec2" or dict(zip(argv, argv[1:])).get("--region") != REGION or argv[1] not in answers:
        sys.exit("fake aws: unexpected: %s" % shlex.join(argv))
    answer = answers[argv[1]][min(n, len(answers[argv[1]]) - 1)]
    if call in before and argv[1] == "authorize-security-group-ingress":
        answer = error("InvalidPermission.Duplicate")
    if isinstance(answer, str) and answer.startswith("An error occurred"):
        print(answer, file=sys.stderr)
        return 254
    print(answer if isinstance(answer, str) else json.dumps(answer))
    return 0


def fake_aws(argv):
    """The AWS CLI as vpn_handoff.yml runs it: the customer gateways of the VPNs' gateway IDs, in order."""
    if "FAKE_AWS_CLI" in os.environ:
        return scripted_aws(argv, json.loads(os.environ["FAKE_AWS_CLI"]))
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
               FAKE_AWS_MARK=os.path.join(tmp, "looked-up"), FAKE_AWS_CALLS=os.path.join(tmp, "calls"),
               ANSIBLE_HOME=os.path.join(tmp, "ansible"), ANSIBLE_REMOTE_TEMP=os.path.join(tmp, "ansible", "tmp"),
               ANSIBLE_COLLECTIONS_PATH=collections, ANSIBLE_ROLES_PATH=os.path.join(ANSIBLE, "roles"))
    try:
        # A case takes seconds; the bound keeps a stuck play from hanging the check.
        p = subprocess.run(["ansible-playbook", "-v", "-i", os.path.join(HERE, "hosts.yml"),
                            os.path.join(HERE, "play.yml"), "-e", json.dumps(c["extra"])],
                           env=env, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired as e:
        return 124, "timed out after %ds" % e.timeout
    return p.returncode, p.stdout + p.stderr


def bad_calls(path, want):
    """Whether the logged AWS calls differ from the wanted ones, each given as words the call must have."""
    with open(path) as f:
        calls = [json.loads(line) for line in f]
    return len(calls) != len(want) or any(not set(w.split()) <= set(c) for w, c in zip(want, calls))


def bad(rc, out, want):
    if "fake-psk" in out or "fake aws: unexpected" in out:
        return True
    if want is None:
        return rc != 0
    if rc == 0:
        return True
    # The error's source excerpt prints neighbouring tasks' messages, which are not the guard firing.
    out = re.sub(r"^Origin: .*\n\n(?:[ ]*\d+(?: .*)?\n)+.*\^ column \d+\n", "", out, flags=re.M)
    return any(w not in out for w in (want if isinstance(want, list) else [want]))


def prepare(tmp):
    """Create the case's fake AWS CLI and modules in its own directory."""
    os.symlink(os.path.abspath(__file__), os.path.join(tmp, "aws"))
    os.mkdir(os.path.join(tmp, "site"))
    with open(os.path.join(tmp, "site", "sitecustomize.py"), "w") as f:
        f.write(SITECUSTOMIZE)
    modules = os.path.join(tmp, "collections", "ansible_collections", "amazon", "aws", "plugins", "modules")
    os.makedirs(modules)
    # teardown.yml loads only if its other modules resolve; no case may run them.
    with open(os.path.join(ANSIBLE, "roles", "evpn_aws_infra", "tasks", "teardown.yml")) as f:
        fakes = dict.fromkeys(re.findall(r"amazon\.aws\.(\w+):", f.read()), "#!/usr/bin/python\nraise SystemExit('no fake')\n")
    fakes.update(ec2_vpc_vpn_info=FAKE_VPN_INFO, ec2_transit_gateway_info=FAKE_TGW_INFO, ec2_vpc_vpn=FAKE_VPN)
    for name, src in fakes.items():
        with open(os.path.join(modules, name + ".py"), "w") as f:
            f.write(src)
    open(os.path.join(tmp, "calls"), "w").close()


def check(c):
    """Run the case; return (whether it failed, rc, output)."""
    with tempfile.TemporaryDirectory() as tmp:
        prepare(tmp)
        rc, out = play(tmp, c)
        failed = bad(rc, out, c["want"]) or (c["looked_up"] and not os.path.exists(os.path.join(tmp, "looked-up")))
        if c["calls"] is not None and bad_calls(os.path.join(tmp, "calls"), c["calls"]):
            with open(os.path.join(tmp, "calls")) as f:
                out, failed = out + "AWS calls:\n" + f.read() + "want: %s\n" % c["calls"], True
        return failed, rc, out


def main():
    with concurrent.futures.ThreadPoolExecutor(min(8, os.cpu_count())) as pool:
        results = list(pool.map(check, CASES))
    for c, (failed, rc, out) in zip(CASES, results):
        print("%s %s" % ("FAIL" if failed else "ok  ", c["name"]))
        if failed:
            print("  want %s, rc=%d\n%s" % (c["want"] or "success", rc, out[-2000:]))
    failed = sum(r[0] for r in results)
    print("%d of %d cases failed" % (failed, len(results)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(fake_aws(sys.argv[1:]) if os.path.basename(sys.argv[0]) == "aws" else main())
