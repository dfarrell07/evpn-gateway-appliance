"""Stateful offline EC2 responses for the AWS CLI and amazon.aws modules."""
from copy import deepcopy
import fnmatch
import json
import os
from pathlib import Path

from botocore.exceptions import ClientError


def select(resources, id_field, params):
    found = []
    ids = params.get(id_field + "s")
    for obj in resources.values():
        fields = {"state": obj["State"], **{"tag:" + t["Key"]: t["Value"] for t in obj["Tags"]}}
        if (not ids or obj[id_field] in ids) and all(
            any(fnmatch.fnmatchcase(fields[f["Name"]], v) for v in f["Values"]) for f in params.get("Filters", [])
        ):
            found.append(obj)
            if obj["State"] == "pending":
                resources[obj[id_field]] = dict(obj, State="available")  # Available on the next describe.
    return found


def gateway_response(gateway):
    return dict(gateway, BgpAsn=str(gateway["BgpAsn"]))


def response(state, action, p):
    cgws, vpns = state["gateways"], state["vpns"]
    if action == "CreateCustomerGateway":
        spec, = p["TagSpecifications"]
        assert spec["ResourceType"] == "customer-gateway"
        identity = {k: p[k] for k in ("Type", "IpAddress", "BgpAsn", "DeviceName")}
        for g in cgws.values():
            if all(g[k] == v for k, v in identity.items()):
                return {"CustomerGateway": gateway_response(g)}
        ident = f"cgw-{len(cgws) + 1}"
        cgws[ident] = dict(identity, CustomerGatewayId=ident, Tags=spec["Tags"], State="pending")
        return {"CustomerGateway": gateway_response(cgws[ident])}
    if action == "DescribeCustomerGateways":
        return {"CustomerGateways": [gateway_response(g) for g in select(cgws, "CustomerGatewayId", p)]}
    if action == "CreateVpnConnection":
        spec, = p["TagSpecifications"]
        assert spec["ResourceType"] == "vpn-connection"
        ip = cgws[p["CustomerGatewayId"]]["IpAddress"]
        options = deepcopy(p["Options"])
        for t, assigned in zip(options["TunnelOptions"], state["fixtures"][ip]["tunnels"], strict=True):
            for old, new in (("IKEVersions", "IkeVersions"), ("DPDTimeoutSeconds", "DpdTimeoutSeconds"),
                             ("DPDTimeoutAction", "DpdTimeoutAction")):
                t[new] = t.pop(old)
            t.update(OutsideIpAddress=assigned["outside_ip"], PreSharedKey=assigned["secret_preshared_key"])
        ident = f"vpn-{len(vpns) + 1}"
        # AWS returns the PSKs in the configuration XML as well as in TunnelOptions.
        tunnels = "".join(f"<ipsec_tunnel><ike><pre_shared_key>{t['PreSharedKey']}</pre_shared_key></ike></ipsec_tunnel>"
                          for t in options["TunnelOptions"])
        vpns[ident] = dict(VpnConnectionId=ident, CustomerGatewayId=p["CustomerGatewayId"],
                           TransitGatewayId=p["TransitGatewayId"], Type=p["Type"], State="pending",
                           Options=options, Tags=spec["Tags"],
                           CustomerGatewayConfiguration=f"<vpn_connection>{tunnels}</vpn_connection>")
        if os.environ.get("AWS_FAKE_WRONG_DH"):
            options["TunnelOptions"][1]["Phase2DHGroupNumbers"] = [{"Value": 19}]
            vpns[ident]["State"] = "available"  # This case only needs the readback.
        return {"VpnConnection": vpns[ident]}
    if action == "DescribeVpnConnections":
        found = select(vpns, "VpnConnectionId", p)
        for vpn in found:
            if vpn["State"] == "deleting":
                vpn["State"] = "deleted"  # The module's waiter observes completion on its first poll.
            if vpn["State"] == "available" and os.environ.get("AWS_FAKE_MISSING_TUNNEL"):
                vpn["Options"]["TunnelOptions"] = vpn["Options"]["TunnelOptions"][:1]
        return {"VpnConnections": found[::-1]}  # EC2 discovery order differs from inventory order.
    if action == "CreateRoute":
        return {"Return": True}
    if action == "DescribeTransitGateways":
        project_filter = {"Filters": [{"Name": "tag:Project", "Values": [state["project"]]}]}
        assert p in ({"TransitGatewayIds": ["tgw-1"]}, project_filter)
        return {"TransitGateways": [{"TransitGatewayId": "tgw-1", "Options": {"AmazonSideAsn": 64512}}]}
    if action == "DeleteVpnConnection":
        vpns[p["VpnConnectionId"]]["State"] = "deleting"
        state["attachments"][p["VpnConnectionId"]] = "deleting"
        return {}
    if action == "DescribeTransitGatewayAttachments":
        if p == {"Filters": [{"Name": "resource-type", "Values": ["direct-connect-gateway"]}]}:
            return {"TransitGatewayAttachments": []}
        filters = {f["Name"]: f["Values"] for f in p["Filters"]}
        assert filters["resource-type"] == ["vpn"]
        rows = []
        poll = state.get("attachment_polls", 0)
        state["attachment_polls"] = poll + 1
        for index, ident in enumerate(filters["resource-id"]):
            if poll > index:
                state["attachments"][ident] = "deleted"
            rows.append({"TransitGatewayAttachmentId": "attach-" + ident, "State": state["attachments"][ident]})
        return {"TransitGatewayAttachments": rows}
    if action == "DeleteCustomerGateway":
        del cgws[p["CustomerGatewayId"]]
        return {}
    raise ValueError("unexpected EC2 operation " + action)


def request(client, action, params):
    assert client.meta.service_model.service_name == "ec2"
    assert client.meta.region_name == os.environ["AWS_FAKE_REGION"], "incorrect EC2 region"
    tmp = Path(os.environ["AWS_FAKE_DIR"])
    path = tmp / "state.json"
    state = json.loads(path.read_text())
    observed = {}
    try:
        if action == "DeleteCustomerGateway":
            assert "deleting" not in state["attachments"].values(), "gateway delete before attachment deletion"
        errors = state["errors"].get(action, [])
        if errors and (code := errors.pop(0)):
            raise ClientError({"Error": {"Code": code, "Message": "injected failure"}}, action)
        result = response(state, action, params)
        # Record only IDs and states from responses, which can also carry keys.
        for kind in ("CustomerGateway", "VpnConnection"):
            rows = [result[kind]] if kind in result else result.get(kind + "s", [])
            observed.update((row[kind + "Id"], row["State"]) for row in rows)
        return result
    finally:
        with (tmp / "calls.log").open("a") as log:
            print(json.dumps([action, params, observed]), file=log)
        path.write_text(json.dumps(state))
