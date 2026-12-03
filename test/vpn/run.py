#!/usr/bin/env python3
"""VPN lifecycle/error tests: fake aws on PATH and a loopback EC2 Query endpoint for real amazon.aws modules.

Both use API-shaped state and one ordered call log. No inherited AWS credentials or configuration are used.
The endpoint serializes responses using botocore's EC2 model, including PSKs that must never reach output.
"""

import copy
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from aws_fake import APIError, fake_aws, isolated_env, request  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
KEYS = ["TEST_ONLY_vpn_key_one_0123456789ab", "TEST_ONLY_vpn_key_two_0123456789ab"]
IP = "8.8.8.8"  # public-safe: ok — synthetic public CGW address; never contacted
CIDRS = ["169.254.10.0/30", "169.254.11.0/30"]
# A second appliance, for the per-appliance loop: its own address, inside CIDRs and keys.
IP2 = "8.8.4.4"  # public-safe: ok — synthetic public CGW address; never contacted
APPLIANCES = {IP: (CIDRS, KEYS, 10), IP2: (["169.254.12.0/30", "169.254.13.0/30"],
                                          ["TEST_ONLY_vpn_key_three_0123456789", "TEST_ONLY_vpn_key_four_01234567890"], 20)}
SECRETS = [k for _, keys, _ in APPLIANCES.values() for k in keys]
PINNED = {
    "IkeVersions": [{"Value": "ikev2"}],
    "Phase1EncryptionAlgorithms": [{"Value": "AES256-GCM-16"}],
    "Phase1IntegrityAlgorithms": [{"Value": "SHA2-256"}], "Phase1DHGroupNumbers": [{"Value": 14}],
    "Phase2EncryptionAlgorithms": [{"Value": "AES256-GCM-16"}],
    "Phase2IntegrityAlgorithms": [{"Value": "SHA2-256"}], "Phase2DHGroupNumbers": [{"Value": 14}],
    "Phase1LifetimeSeconds": 28800, "Phase2LifetimeSeconds": 3600,
    "RekeyMarginTimeSeconds": 270, "RekeyFuzzPercentage": 100,
    "DpdTimeoutSeconds": 40, "DpdTimeoutAction": "clear", "StartupAction": "add",
}


def tags(kind, ip=IP):
    return [{"Key": "Project", "Value": "ega-test"}, {"Key": "Name", "Value": f"ega-test-{kind}-{ip}"}]


def gateway(ip=IP, ident="cgw-00000001"):
    return {"CustomerGatewayId": ident, "State": "available", "Type": "ipsec.1", "IpAddress": ip,
            "BgpAsn": "65044", "Tags": tags("cgw", ip)}


def vpn(state="available", ident="vpn-00000001", ip=IP):
    cidrs, keys, outside = APPLIANCES[ip]
    return {"VpnConnectionId": ident, "CustomerGatewayId": "cgw-00000001", "TransitGatewayId": "tgw-00000001",
            "State": state, "Type": "ipsec.1", "Tags": tags("vpn", ip),
            "CustomerGatewayConfiguration": "<config>" + keys[0] + " " + keys[1] + "</config>",
            "Options": {"StaticRoutesOnly": False, "TunnelOptions": [
                dict(copy.deepcopy(PINNED), TunnelInsideCidr=c, OutsideIpAddress=f"192.0.2.{outside + i}",
                     PreSharedKey=k) for i, (c, k) in enumerate(zip(cidrs, keys))]}}


def handoff_for(ip):
    cidrs, keys, outside = APPLIANCES[ip]
    return {"customer_gateway_ip": ip, "tunnels": [
        {"outside_ip": f"192.0.2.{outside + i}", "inside_cidr": c, "aws_bgp_asn": 64512, "cgw_bgp_asn": 65044,
         "secret_preshared_key": k} for i, (c, k) in enumerate(zip(cidrs, keys))]}


BASE = {"gateways": [], "vpns": [], "errors": {}}


def matches(obj, filters):
    for name, values in filters.items():
        if name.startswith("tag:"):
            value = next((t["Value"] for t in obj["Tags"] if t["Key"] == name[4:]), "")
        elif name == "state":
            value = obj["State"]
        else:
            raise ValueError("unsupported filter: " + name)
        if not any(fnmatch.fnmatchcase(value, v) for v in values):
            return False
    return True


def vpn_request(st, call):
    action, params = call["action"], call["params"]
    errors = st["errors"].get(action, [])
    error = errors.pop(0) if errors else None
    if error:
        raise APIError(error)
    if action == "CreateCustomerGateway":
        assert params["Type"] == "ipsec.1" and params["BgpAsn"] == "65044"
        assert params["DeviceName"] == "ega-test-cgw-" + params["IpAddress"]
        g = next((g for g in st["gateways"] if all(g[k] == params[k] for k in ("Type", "IpAddress", "BgpAsn"))
                  and g["State"] != "deleted"), None)
        if g is None:
            g = gateway(params["IpAddress"], ident="cgw-%08d" % (len(st["gateways"]) + 1))
            assert {t["Key"]: t["Value"] for t in params["Tags"]} == {t["Key"]: t["Value"] for t in g["Tags"]}
            st["gateways"].append(g)
        out = {"CustomerGateway": g}
    elif action == "CreateVpnConnection":
        assert params["Type"] == "ipsec.1" and params["TransitGatewayId"] == "tgw-00000001"
        assert params["Options"]["StaticRoutesOnly"] is False
        tunnels = params["Options"].get("TunnelOptions", [])
        if len(tunnels) != 2:
            raise APIError("InvalidParameterValue", "Exactly two TunnelOptions entries are required")
        ip = next(g["IpAddress"] for g in st["gateways"] if g["CustomerGatewayId"] == params["CustomerGatewayId"])
        for i, t in enumerate(tunnels):
            expected = dict(PINNED, TunnelInsideCidr=APPLIANCES[ip][0][i])
            expected = {{"IkeVersions": "IKEVersions", "DpdTimeoutSeconds": "DPDTimeoutSeconds",
                         "DpdTimeoutAction": "DPDTimeoutAction"}.get(k, k): v for k, v in expected.items()}
            assert t == expected, "create did not pin the tunnel profile"
        v = vpn(ident="vpn-%08d" % (len(st["vpns"]) + 1), ip=ip)
        v.update(CustomerGatewayId=params["CustomerGatewayId"], Tags=params["Tags"])
        for change in st.get("readback", []):
            t = v["Options"]["TunnelOptions"][change[0]]
            if change[2] is None:
                t.pop(change[1])
            else:
                t[change[1]] = change[2]
        st["vpns"].append(v)
        out = {"VpnConnection": v}
    elif action in ("DescribeVpnConnections", "DescribeCustomerGateways"):
        is_vpn = action == "DescribeVpnConnections"
        kind, key = ("vpns", "VpnConnectionId") if is_vpn else ("gateways", "CustomerGatewayId")
        ids = params.get(key + "s", [])
        filters = params.get("Filters", {})
        if not ids and not any(name.startswith("tag:") for name in filters):
            raise APIError("InvalidParameterValue", "IDs or a tag filter are required")
        found = [o for o in st[kind] if (not ids or o[key] in ids) and matches(o, filters)]
        out = {"VpnConnections" if is_vpn else "CustomerGateways": copy.deepcopy(found)}
        call["states"] = {o[key]: o["State"] for o in found}
        if is_vpn:
            for v in found:
                if v["State"] == "deleting":
                    v["State"] = "deleted"  # The first describe still reports deleting.
    elif action == "DeleteVpnConnection":
        v = next(v for v in st["vpns"] if v["VpnConnectionId"] == params["VpnConnectionId"])
        v["State"] = "deleting"
        st.setdefault("attachment_states", {})[v["VpnConnectionId"]] = "deleting"
        st.setdefault("gateway_in_use", []).append(v["CustomerGatewayId"])
        out = {}
    elif action == "DescribeTransitGateways":
        assert params["TransitGatewayIds"] == ["tgw-00000001"]
        out = {"TransitGateways": [{"TransitGatewayId": "tgw-00000001", "State": "available",
                                    "Options": {"AmazonSideAsn": 64512}}]}
    elif action == "DescribeTransitGatewayAttachments":
        assert params["Filters"]["resource-type"] == ["vpn"]
        found = [v for v in st["vpns"] if v["VpnConnectionId"] in params["Filters"]["resource-id"]]
        states = st.setdefault("attachment_states", {})
        out = {"TransitGatewayAttachments": [
            {"TransitGatewayAttachmentId": "tgw-attach-" + v["VpnConnectionId"],
             "ResourceId": v["VpnConnectionId"], "State": states.get(v["VpnConnectionId"], v["State"])}
            for v in found]}
        call["states"] = {a["ResourceId"]: a["State"] for a in out["TransitGatewayAttachments"]}
        states.update({v["VpnConnectionId"]: v["State"] for v in found})
    elif action == "DeleteCustomerGateway":
        ident = params["CustomerGatewayId"]
        if any(v["CustomerGatewayId"] == ident and v["State"] != "deleted" for v in st["vpns"]):
            raise APIError("IncorrectState")
        # The VPN can hold its gateway briefly even after its attachment is reported deleted.
        if ident in st.get("gateway_in_use", []):
            st["gateway_in_use"].remove(ident)
            raise APIError("IncorrectState")
        next(g for g in st["gateways"] if g["CustomerGatewayId"] == ident)["State"] = "deleted"
        out = {}
    else:
        raise ValueError("unsupported action: " + action)
    return out


def aws_request(st, call, opts):
    argv = call["argv"]
    assert argv[0] == "ec2" and opts["region"] == ["us-west-2"]
    params = {}
    for name, values in opts.items():
        if name in ("region", "query", "output"):
            continue
        if name == "filters":
            params["Filters"] = dict((v.split(",Values=", 1)[0][5:], v.split(",Values=", 1)[1].split(","))
                                     for v in values)
        elif name == "tag-specifications":
            params["Tags"] = [{"Key": k, "Value": v} for k, v in re.findall(r"\{Key=([^,]+),Value=([^}]+)}", values[0])]
        else:
            key = "".join(w.title() for w in name.split("-"))
            params[key] = json.loads(values[0]) if name == "options" else values if name.endswith("-ids") else values[0]
    call.update(action="".join(w.title() for w in argv[1].split("-")), params=params)
    return vpn_request(st, call)


def xml_value(node, shape, value):
    if shape.type_name == "structure":
        for name, val in value.items():
            member = shape.members[name]
            xml_value(ET.SubElement(node, member.serialization.get("name", name)), member, val)
    elif shape.type_name == "list":
        for val in value:
            xml_value(ET.SubElement(node, "item"), shape.member, val)
    else:
        node.text = str(value).lower() if isinstance(value, bool) else str(value)


class EC2Query(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        query = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        action = query.pop("Action")[0]
        query.pop("Version")
        params, filters = {}, {}
        for name, values in query.items():
            if name.startswith("Filter.") and name.endswith(".Name"):
                prefix = name.rsplit(".", 1)[0] + ".Value."
                filters[values[0]] = [v[0] for k, v in query.items() if k.startswith(prefix)]
            elif "." in name and not name.startswith("Filter."):
                key = name.split(".")[0]
                params.setdefault(key if key.endswith("Ids") else key + "s", []).extend(values)
            elif "." not in name:
                params[name] = values[0]
        if filters:
            params["Filters"] = filters
        try:
            assert action in ("DescribeVpnConnections", "DeleteVpnConnection", "DescribeTransitGateways")
            result = request(self.server.tmp, {"source": "query", "action": action, "params": params}, vpn_request)
            root = ET.Element(action + "Response", xmlns="http://ec2.amazonaws.com/doc/2016-11-15/")
            if result:
                xml_value(root, self.server.model.operation_model(action).output_shape, result)
            status = 200
        except APIError as e:
            root = ET.Element("Response")
            error = ET.SubElement(ET.SubElement(root, "Errors"), "Error")
            ET.SubElement(error, "Code").text = str(e)
            ET.SubElement(error, "Message").text = e.message
            ET.SubElement(root, "RequestID").text = "test-request"
            status = 503 if str(e) == "RequestLimitExceeded" else 400
        except Exception:
            root = ET.Element("InvalidFakeRequest")
            status = 500
        body = ET.tostring(root)
        self.send_response(status)
        self.send_header("Content-Type", "text/xml")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run(tmp, steps, st, want=None, extra=None, inventory="localhost,"):
    with open(os.path.join(tmp, "state.json"), "w") as f:
        json.dump(st, f)
    open(os.path.join(tmp, "calls.log"), "w").close()
    with open(os.path.join(tmp, "endpoint")) as f:
        endpoint = f.read()
    env = isolated_env(tmp)
    # AWS_URL is amazon.aws's endpoint override; AWS_ENDPOINT_URL also fences botocore clients.
    env.update(AWS_URL=endpoint, AWS_ENDPOINT_URL=endpoint,
               ANSIBLE_COLLECTIONS_PATH=os.path.join(tmp, "collections") + os.pathsep + env["ANSIBLE_COLLECTIONS_PATH"])
    extra = dict(steps=steps, ansible_python_interpreter=sys.executable,
                 evpn_aws_infra_project_name="ega-test", evpn_aws_infra_aws_region="us-west-2",
                 bgp={"onprem_asn": 65044}, _evpn_aws_infra_region="us-west-2",
                 _evpn_aws_infra_tgw={"stdout": "tgw-00000001"}, **(extra or {}))
    if inventory == "localhost,":  # Extra vars would override the two-appliance inventory's host variables.
        extra["evpn_aws_infra_vpn_customer_gateway_ip"] = IP
    p = subprocess.run(["ansible-playbook", "-v", "-i", inventory, os.path.join(HERE, "play.yml"),
                        "-e", json.dumps(extra)], env=env, capture_output=True, text=True, timeout=150)
    with open(os.path.join(tmp, "calls.log")) as f, open(os.path.join(tmp, "state.json")) as g:
        calls, state = [json.loads(line) for line in f], json.load(g)
    out = p.stdout + p.stderr
    assert not any(k in out for k in SECRETS), "printed a VPN pre-shared key"
    assert (p.returncode == 0) == (want is None) and (want is None or want in out), out[-5000:]
    assert all(c.get("error") != "invalid fake request" for c in calls), "unsupported AWS request"
    for c in calls:
        if c["action"] in ("DescribeVpnConnections", "DescribeCustomerGateways") and c["params"].get("Filters"):
            kind = "vpn" if c["action"] == "DescribeVpnConnections" else "cgw"
            expected = {"tag:Project": ["ega-test"], "tag:Name": [f"ega-test-{kind}-*"]}
            if "vpn_handoff" in steps and kind == "vpn":
                expected["state"] = ["available"]
            assert c["params"]["Filters"] == expected, c
    return calls, state


def actions(calls):
    return [c["action"] for c in calls]


def writes(calls):
    return [c for c in calls if c["action"].startswith(("Create", "Delete"))]


def named(resources, name):
    return next(r for r in resources if {"Key": "Name", "Value": name} in r["Tags"])


def orphan(tmp, st):
    # A gateway for the same IP but another ASN must not be reused.
    st["gateways"] = [dict(gateway(), BgpAsn="65045", Tags=[])]
    st["errors"]["CreateVpnConnection"] = ["InternalError"]
    calls, st = run(tmp, ["vpn_preflight", "vpn"], st, "TEST injected")
    assert actions(writes(calls)) == ["CreateCustomerGateway", "CreateVpnConnection"]
    assert len(st["gateways"]) == 2 and not st["vpns"]
    calls, st = run(tmp, ["vpn_preflight", "vpn"], st)
    assert actions(calls) == ["DescribeVpnConnections", "CreateCustomerGateway", "DescribeCustomerGateways",
                              "CreateVpnConnection", "DescribeVpnConnections"]
    assert len(st["gateways"]) == 2 and len(st["vpns"]) == 1
    assert named(st["vpns"], "ega-test-vpn-" + IP)["CustomerGatewayId"] == named(
        st["gateways"], "ega-test-cgw-" + IP)["CustomerGatewayId"]
    calls, after = run(tmp, ["vpn_preflight"], st, "A project VPN already exists")
    assert not writes(calls) and after == st


def drift(tmp, st, field, value):
    st["readback"] = [[1, field, value]]
    calls, st = run(tmp, ["vpn_preflight", "vpn"], st, "AWS did not apply the requested VPN tunnel")
    assert actions(writes(calls)) == ["CreateCustomerGateway", "CreateVpnConnection"]
    assert named(st["vpns"], "ega-test-vpn-" + IP)["State"] == "available"  # Left for teardown.


def handoff(tmp, st, pending=False):
    st.update(gateways=[gateway()], vpns=[vpn("pending" if pending else "available")])
    expected = {IP: handoff_for(IP)}
    calls, after = run(tmp, ["vpn_handoff"], st, "Expected one available VPN" if pending else None,
                       {} if pending else {"expected_handoff": expected})
    assert after == st and not writes(calls)
    assert calls[0]["params"]["Filters"]["state"] == ["available"]
    if not pending:
        assert actions(calls) == ["DescribeVpnConnections", "DescribeCustomerGateways", "DescribeTransitGateways"]


def teardown(tmp, st):
    foreign_tags = [{"Key": "Project", "Value": "other-project"}]
    foreign_gateway = dict(gateway(ident="cgw-00000002"), Tags=foreign_tags)
    foreign_vpn = dict(vpn(ident="vpn-00000002"), CustomerGatewayId="cgw-00000002", Tags=foreign_tags)
    st.update(gateways=[gateway(), foreign_gateway], vpns=[vpn(), foreign_vpn])
    st["errors"]["DeleteCustomerGateway"] = ["RequestLimitExceeded"]
    calls, st = run(tmp, ["teardown_vpn"], st)
    assert actions(writes(calls)) == ["DeleteVpnConnection"] + ["DeleteCustomerGateway"] * 3
    names = actions(calls)
    deleted = names.index("DeleteVpnConnection")
    attachments = names.index("DescribeTransitGatewayAttachments")
    assert deleted < attachments < names.index("DeleteCustomerGateway")
    assert [c["states"] for c in calls[deleted + 1:attachments] if c["action"] == "DescribeVpnConnections"] == [
        {"vpn-00000001": "deleting"}, {"vpn-00000001": "deleted"}]
    assert [c["states"] for c in calls if c["action"] == "DescribeTransitGatewayAttachments"] == [
        {"vpn-00000001": "deleting"}, {"vpn-00000001": "deleted"}]
    assert [c.get("error") for c in calls if c["action"] == "DeleteCustomerGateway"] == [
        "RequestLimitExceeded", "IncorrectState", None]
    assert st["gateways"] == [dict(gateway(), State="deleted"), foreign_gateway]
    assert st["vpns"] == [vpn("deleted"), foreign_vpn]
    assert not any(c["params"].get("VpnConnectionId") == foreign_vpn["VpnConnectionId"] or
                   c["params"].get("CustomerGatewayId") == foreign_gateway["CustomerGatewayId"] for c in writes(calls))


def teardown_denied(tmp, st):
    st.update(gateways=[gateway()], vpns=[vpn()])
    st["errors"]["DeleteVpnConnection"] = ["UnauthorizedOperation"]
    calls, after = run(tmp, ["teardown_vpn"], st, "UnauthorizedOperation")
    assert actions(writes(calls)) == ["DeleteVpnConnection"]
    assert next(c for c in calls if c["action"] == "DeleteVpnConnection")["error"] == "UnauthorizedOperation"
    assert after["gateways"] == st["gateways"] and after["vpns"] == st["vpns"]


def two_appliances(tmp, st):
    inventory = os.path.join(tmp, "two.yml")
    with open(inventory, "w") as f:
        json.dump({"onprem_appliances": {"hosts": {
            name: {"evpn_aws_infra_vpn_customer_gateway_ip": ip, "evpn_aws_infra_vpn_tunnel_inside_cidrs": cidrs}
            for name, (ip, (cidrs, _, _)) in zip(("appliance-a", "appliance-b"), APPLIANCES.items())}}}, f)
    calls, st = run(tmp, ["vpn_preflight", "vpn"], st, inventory=inventory)
    assert actions(writes(calls)) == ["CreateCustomerGateway", "CreateVpnConnection"] * 2
    for ip in APPLIANCES:
        cgw = named(st["gateways"], "ega-test-cgw-" + ip)
        assert cgw["IpAddress"] == ip and named(st["vpns"], "ega-test-vpn-" + ip)["CustomerGatewayId"] == \
            cgw["CustomerGatewayId"]
    assert len({g["CustomerGatewayId"] for g in st["gateways"]}) == len(st["vpns"]) == 2
    calls, st = run(tmp, ["vpn_handoff"], st, extra={"expected_handoff": {ip: handoff_for(ip) for ip in APPLIANCES}},
                    inventory=inventory)
    assert not writes(calls)
    calls, st = run(tmp, ["teardown_vpn"], st, inventory=inventory)
    assert sorted(actions(writes(calls))) == ["DeleteCustomerGateway"] * 4 + ["DeleteVpnConnection"] * 2
    assert [c.get("error") for c in calls if c["action"] == "DeleteCustomerGateway"] == [
        "IncorrectState", None] * 2
    assert all(r["State"] == "deleted" for r in st["gateways"] + st["vpns"])


JOBS = [
    ("VPN task rerun reuses an orphan customer gateway; an existing VPN blocks rerun", orphan),
    ("readback rejects a changed pinned option on the second tunnel", lambda t, s: drift(t, s, "Phase2LifetimeSeconds", 7200)),
    ("readback rejects an omitted pinned option", lambda t, s: drift(t, s, "IkeVersions", None)),
    ("handoff refuses a pending VPN", lambda t, s: handoff(t, s, pending=True)),
    ("handoff carries both PSKs without printing them", handoff),
    ("customer-gateway delete retries throttling and IncorrectState after VPN deletion; foreign resources survive", teardown),
    ("VPN teardown reports UnauthorizedOperation without printing PSKs", teardown_denied),
    ("two appliances each get their own customer gateway, VPN and handoff; teardown removes both", two_appliances),
]


def isolated(job):
    import botocore.session

    name, check = job
    with tempfile.TemporaryDirectory() as tmp:
        os.symlink(os.path.join(HERE, "run.py"), os.path.join(tmp, "aws"))
        collections = os.path.join(tmp, "collections", "ansible_collections", "network")
        os.makedirs(collections)
        for collection, path in (("evpn_gateway", "ansible"), ("evpn_gateway_test", "test/ansible")):
            os.symlink(os.path.join(ROOT, path), os.path.join(collections, collection))
        server = HTTPServer(("127.0.0.1", 0), EC2Query)
        server.tmp = tmp
        server.model = botocore.session.get_session().get_service_model("ec2")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        with open(os.path.join(tmp, "endpoint"), "w") as f:
            f.write("http://127.0.0.1:%d" % server.server_port)
        st = copy.deepcopy(BASE)
        try:
            check(tmp, st)
            return name, None
        except Exception as e:
            # Do not echo secrets even when a harness assertion fails.
            message = str(e) or type(e).__name__
            for key in SECRETS:
                message = message.replace(key, "<PSK>")
            return name, message
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


def main():
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(isolated, JOBS))
    for name, error in results:
        print(("FAIL " if error else "ok   ") + name + ("\n  " + error if error else ""))
    failed = sum(error is not None for _, error in results)
    print(f"{failed} of {len(results)} cases failed ({time.monotonic() - start:.1f}s)")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(fake_aws(sys.argv[1:], aws_request) if os.path.basename(sys.argv[0]) == "aws" else main())
