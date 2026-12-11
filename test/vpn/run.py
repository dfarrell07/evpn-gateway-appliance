#!/usr/bin/env python3
"""Run the VPN lifecycle on the controller, with all EC2 requests served from temporary state."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

from botocore.exceptions import ParamValidationError
from botocore.session import get_session
import yaml

import ec2

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROJECT = "ega-test"
REGION = "us-west-2"
NETWORK_CIDR = "192.0.2.128/25"
PAIR = {
    "8.8.8.8": ("appliance-a", ["169.254.10.0/30", "169.254.11.0/30"]),  # public-safe: ok — synthetic, never contacted
    "8.8.4.4": ("appliance-b", ["169.254.12.0/30", "169.254.13.0/30"]),  # public-safe: ok — synthetic, never contacted
}
PROFILE = {
    "IKEVersions": [{"Value": "ikev2"}],
    "Phase1EncryptionAlgorithms": [{"Value": "AES256-GCM-16"}],
    "Phase2EncryptionAlgorithms": [{"Value": "AES256-GCM-16"}],
    "Phase1IntegrityAlgorithms": [{"Value": "SHA2-256"}],
    "Phase2IntegrityAlgorithms": [{"Value": "SHA2-256"}],
    "Phase1DHGroupNumbers": [{"Value": 14}],
    "Phase2DHGroupNumbers": [{"Value": 14}],
    "Phase1LifetimeSeconds": 28800, "Phase2LifetimeSeconds": 3600,
    "RekeyMarginTimeSeconds": 270, "RekeyFuzzPercentage": 100,
    "DPDTimeoutSeconds": 40, "DPDTimeoutAction": "clear", "StartupAction": "add",
}


def assert_project_filters(calls, lookup="DescribeVpnConnections", kind="vpn", **extra):
    params = next(p for op, p in calls if op == lookup)
    assert {f["Name"]: f["Values"] for f in params["Filters"]} == {
        "tag:Project": [PROJECT], "tag:Name": [f"{PROJECT}-{kind}-*"], **extra}


def write_ops(calls):
    return [op for op, _ in calls if not op.startswith("Describe")]


def require_fake_checks_names(env):
    """The fake must refuse a request or response field that EC2 does not have."""
    with patch.dict(os.environ, env, clear=True):
        client = get_session().create_client("ec2", region_name=REGION)
        for params, result, name in (
                ({"CustomerGatewayId": ["cgw-1"]}, {}, "CustomerGatewayId"),
                ({}, {"CustomerGateways": [{"CustomerGatewayID": "cgw-1"}]}, "CustomerGatewayID")):
            with patch.object(ec2, "response", return_value=result):
                try:
                    ec2.request(client, "DescribeCustomerGateways", params)
                except ParamValidationError as error:
                    assert f'Unknown parameter in {"input" if params else "CustomerGateways[0]"}: "{name}"' in str(error), error
                else:
                    raise AssertionError(f"the fake accepted {name}")


def assert_provision_polls(events):
    gateway = vpn = None
    created_vpns = set()
    available = set()
    for op, params, observed in events:
        if op == "CreateCustomerGateway":
            gateway, = observed
        elif op == "DescribeCustomerGateways" and gateway:
            assert params.get("CustomerGatewayIds") == [gateway]
        elif op == "CreateVpnConnection":
            assert params["CustomerGatewayId"] == gateway and gateway in available
            if observed:  # The failure injection returns no VPN.
                vpn, = observed
                created_vpns.add(vpn)
        elif op == "DescribeVpnConnections" and vpn:
            assert params.get("VpnConnectionIds") == [vpn], f"expected readback of {vpn}, got {params}"
        elif op == "CreateRoute" and params["RouteTableId"] == "rtb-infra":
            assert len(created_vpns) == len(PAIR) and created_vpns <= available, "route created before observing both VPNs available"
        if op.startswith("Describe"):
            available.update(ident for ident, status in observed.items() if status == "available")


def lifecycle(tmp):
    hosts, fixtures = {}, {}
    for ip, (host, cidrs) in PAIR.items():
        source = ROOT / f"test/e2e/inventory/ipsec/host_vars/{host}.yml"
        handoff = yaml.safe_load(source.read_text())["evpn_onprem_appliance_ipsec"]
        handoff["customer_gateway_ip"] = ip
        fixtures[ip] = handoff
        hosts[host] = dict(evpn_aws_infra_vpn_customer_gateway_ip=ip, expected_handoff=handoff,
                           bgp={"onprem_asn": handoff["tunnels"][0]["cgw_bgp_asn"]},
                           evpn_aws_infra_vpn_tunnel_inside_cidrs=cidrs)
    secrets = [t["secret_preshared_key"] for h in fixtures.values() for t in h["tunnels"]]
    assert len(set(secrets)) == 4 and all(secrets)
    inventory = tmp / "inventory.yml"
    shared = dict(tunnel={"type": "ipsec", "network_cidr": NETWORK_CIDR}, ansible_python_interpreter=sys.executable,
                  evpn_aws_infra_admin_cidr="192.0.2.0/24", evpn_aws_infra_router_ami="ami-test",
                  evpn_aws_infra_project_name=PROJECT, evpn_aws_infra_aws_region=REGION)
    inventory.write_text(json.dumps({"all": {"vars": shared, "children": {"onprem_appliances": {"hosts": hosts}}}}))
    # Intercept botocore before transport; the dead endpoint also fences any unpatched client.
    (tmp / "sitecustomize.py").write_text(
        "import os, sys\n"
        "if os.path.basename(sys.argv[0]) == 'aws':\n"
        "    import awscli  # An aws CLI that bundles botocore selects it here.\n"
        "if os.path.basename(sys.argv[0]) == 'ansible-playbook':  # The fake moves on per call, not over time.\n"
        "    import time\n"
        "    sleep = time.sleep\n"
        "    time.sleep = lambda seconds: sleep(min(seconds, 0.1))\n"
        "from botocore.client import BaseClient\n"
        "from ec2 import request\nBaseClient._make_api_call = request\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "ANSIBLE_"))}
    log = tmp / "ansible.log"
    calls = tmp / "calls.log"
    env.update(AWS_FAKE_DIR=str(tmp), AWS_FAKE_REGION=REGION, AWS_ENDPOINT_URL="http://127.0.0.1:9", AWS_URL="http://127.0.0.1:9",
               AWS_EC2_METADATA_DISABLED="true",
               AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1",
               ANSIBLE_CONFIG=str(ROOT / "ansible/ansible.cfg"), ANSIBLE_REMOTE_TEMP=str(tmp / "remote"),
               ANSIBLE_HOME=str(tmp / "home"), ANSIBLE_LOG_PATH=str(log), ANSIBLE_PIPELINING="true",
               ANSIBLE_ROLES_PATH=os.pathsep.join(map(str, [tmp / "roles", ROOT / "ansible/roles"])),
               PYTHONPATH=os.pathsep.join(map(str, [tmp, HERE])), PYTHONDONTWRITEBYTECODE="1")
    collections = os.pathsep.join((str(Path.home() / ".ansible/collections"), "/usr/share/ansible/collections"))
    env["ANSIBLE_COLLECTIONS_PATH"] = os.environ.get("ANSIBLE_COLLECTIONS_PATH", collections)
    for credential in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        env[credential] = os.urandom(16).hex()
        secrets.append(env[credential])
    path = tmp / "state.json"
    path.write_text(json.dumps(dict(gateways={}, vpns={}, attachments={}, routes={}, errors={}, fixtures=fixtures)))

    def state():
        return json.loads(path.read_text())

    def live_gateways():
        return [ident for ident, g in state()["gateways"].items() if g["State"] != "deleted"]

    require_fake_checks_names(env)

    @contextmanager
    def restore_fixture():
        saved = path.read_text()
        try:
            yield
        finally:
            path.write_text(saved)

    @contextmanager
    def inject(action, *errors):
        data = state()
        data["errors"][action] = list(errors)
        path.write_text(json.dumps(data))
        try:
            yield
            assert not state()["errors"][action], f"{action} did not reach every injected response"
        finally:
            data = state()
            del data["errors"][action]
            path.write_text(json.dumps(data))

    def run(label, play, *failures, args=()):
        print(label, flush=True)
        log.write_text("")
        calls.write_text("")
        p = subprocess.run(["ansible-playbook", "-v", "-i", inventory, play, *args], env=env,
                           capture_output=True, text=True, timeout=300)
        out = p.stdout + p.stderr
        recorded = log.read_text()
        trace = calls.read_text()
        for name, content in (("output", out), ("Ansible log", recorded), ("AWS call log", trace)):
            assert not any(key in content for key in secrets), f"{label} leaked a secret in {name}"
        assert "PLAY RECAP" in out and "PLAY RECAP" in recorded, out[-2000:]
        events = [json.loads(line) for line in trace.splitlines()]
        if play == provision:
            assert_provision_polls(events)
        requests = [(op, params) for op, params, _ in events]
        for op, params in requests:
            if op == "CreateVpnConnection":
                ip = state()["gateways"][params["CustomerGatewayId"]]["IpAddress"]
                # Exact equality also rejects a caller-supplied PreSharedKey.
                assert params["Options"]["TunnelOptions"] == [
                    dict(PROFILE, TunnelInsideCidr=cidr) for cidr in PAIR[ip][1]], f"unexpected tunnel options for {ip}"
        if not failures:
            assert p.returncode == 0, out[-2000:]
        else:
            assert p.returncode != 0, f"{label}: unexpectedly succeeded"
            for message in failures:
                assert message in out, f"{label}: expected failure containing {message!r}"
        return requests

    def require_refusal(count):
        assert len(state()["vpns"]) == count
        refused = run(f"refuse provisioning with {count} project VPN(s)", ROOT / "ansible/playbooks/provision-aws.yml",
                      "A project VPN already exists")
        assert_project_filters(refused)
        assert not write_ops(refused), "AWS write before refusal"

    # Run the production return routes and VPN includes in role order, skipping unrelated infrastructure.
    role = tmp / "roles/vpn_provision"
    shutil.copytree(ROOT / "ansible/roles/evpn_aws_infra", role)
    main = role / "tasks/main.yml"
    role_tasks = yaml.safe_load(main.read_text())
    included = {t.get("ansible.builtin.include_tasks"): t.get("when") for t in role_tasks}
    assert included.get("vpn_preflight.yml") == included.get("vpn.yml") == "tunnel.type == 'ipsec'"

    main.parent.chmod(0o755)  # the copy keeps the read-only source tree's modes
    main.unlink()
    last_setup = next(i for i, t in enumerate(role_tasks) if t["name"] == "Wait for SSH on Workload")
    main.write_text(json.dumps([t for i, t in enumerate(role_tasks)
                                if i > last_setup or t.get("ansible.builtin.include_tasks") in ("vpn_preflight.yml", "vpn.yml")]))
    provision = HERE / "provision.yml"

    def provision_pair(label):
        calls = run(label, provision)
        assert_project_filters(calls)
        routes = [p for op, p in calls if op == "CreateRoute"]
        assert routes == [
            {"RouteTableId": table, "DestinationCidrBlock": NETWORK_CIDR, "TransitGatewayId": "tgw-1"}
            for table in ("rtb-workload", "rtb-infra")
        ], f"expected workload then infra return routes, got {routes}"
        assert write_ops(calls) == ["CreateRoute"] + ["CreateCustomerGateway", "CreateVpnConnection"] * 2 + ["CreateRoute"]

    with inject("CreateVpnConnection", "InternalError"):
        partial = run("partial provisioning failure", provision, "InternalError")
    assert [p["RouteTableId"] for op, p in partial if op == "CreateRoute"] == ["rtb-workload"], "missing workload return route"
    assert write_ops(partial) == ["CreateRoute", "CreateCustomerGateway", "CreateVpnConnection"]
    assert_project_filters(partial)
    leftover, = state()["gateways"]
    assert not state()["vpns"]

    # A bad readback leaves exactly one VPN for the full playbook's preflight to find.
    with restore_fixture():
        with patch.dict(env, AWS_FAKE_WRONG_DH="1"):
            drifted = run("reject changed DH on the second tunnel", provision,
                          "AWS did not apply the requested VPN tunnel options")
        assert [p["RouteTableId"] for op, p in drifted if op == "CreateRoute"] == ["rtb-workload"]
        # A VPN that is still pending must block provisioning too.
        fake = state()
        vpn, = fake["vpns"].values()
        vpn["State"] = "pending"
        path.write_text(json.dumps(fake))
        require_refusal(1)
    with restore_fixture(), patch.dict(env, AWS_FAKE_MISSING_TUNNEL="1"):
        missing = run("reject readback with only the first tunnel", provision, "AWS did not return both requested VPN tunnels")
        assert [p["RouteTableId"] for op, p in missing if op == "CreateRoute"] == ["rtb-workload"]

    provision_pair("retry provisioning the pair")
    assert any("ok: [localhost]" in line and "rtb-workload" in line and "(RouteAlreadyExists)" in line
               for line in log.read_text().splitlines()), "expected the duplicate workload route to be reported unchanged"
    data = state()
    assert len(data["gateways"]) == len(data["vpns"]) == 2
    assert {g["IpAddress"] for g in data["gateways"].values()} == set(fixtures)
    assert {v["CustomerGatewayId"] for v in data["vpns"].values()} == set(data["gateways"])
    assert leftover in data["gateways"]
    for vpn in data["vpns"].values():
        gateway = data["gateways"][vpn["CustomerGatewayId"]]
        ip = gateway["IpAddress"]
        assert int(gateway["BgpAsn"]) == fixtures[ip]["tunnels"][0]["cgw_bgp_asn"]
        assert gateway["Type"] == "ipsec.1" and gateway["DeviceName"] == f"{PROJECT}-cgw-{ip}"
        assert vpn["Type"] == "ipsec.1" and vpn["Options"]["StaticRoutesOnly"] is False
        for obj, kind in ((gateway, "cgw"), (vpn, "vpn")):
            assert {t["Key"]: t["Value"] for t in obj["Tags"]} == {"Project": PROJECT, "Name": f"{PROJECT}-{kind}-{ip}"}

    require_refusal(2)

    # The shipped tunnel status check waits for every tunnel. Fewer retries keep the failing case short.
    status = role / "tasks/vpn_status.yml"
    text = status.read_text()
    assert text.count("retries: 30\n") == 1
    status.unlink()
    status.write_text(text.replace("retries: 30\n", "retries: 2\n"))
    tunnel = next(iter(fixtures.values()))["tunnels"][1]["outside_ip"]
    for label, polls, failures in (
            ("wait for a tunnel to come UP", 1, ()),
            ("reject one tunnel DOWN", 100, ("Every appliance's two AWS VPN tunnels must be UP", f"{tunnel} DOWN"))):
        with restore_fixture():
            path.write_text(json.dumps(dict(state(), down_tunnels={tunnel: polls})))
            polled = run(label, HERE / "status.yml", *failures)
            assert len(polled) > 1 and {op for op, _ in polled} == {"DescribeVpnConnections"}
            assert_project_filters(polled, state=["available"])

    # Exercise the shipped assignment on both hosts, stopping before deploy changes any host.
    deploy = yaml.safe_load((ROOT / "ansible/playbooks/deploy.yml").read_text())
    handoff, = [play for play in deploy if play.get("name") == "Check and load the IPsec handoff"]
    verify = {"name": "Verify each appliance handoff", "hosts": "onprem_appliances", "gather_facts": False,
              "tasks": [{"name": "Compare both tunnels and keys", "no_log": True,
                         "ansible.builtin.assert": {"that": "evpn_onprem_appliance_ipsec == expected_handoff"}}]}
    (tmp / "handoff.yml").write_text(json.dumps([handoff, verify]))
    handoff_calls = run("per-appliance handoff", tmp / "handoff.yml")
    assert {op for op, _ in handoff_calls} == {"DescribeVpnConnections", "DescribeCustomerGateways", "DescribeTransitGateways"}
    for op, params in handoff_calls:
        if op == "DescribeCustomerGateways":
            assert sorted(params["CustomerGatewayIds"]) == sorted(data["gateways"])
    assert_project_filters(handoff_calls, state=["available"])

    teardown = HERE / "teardown.yml"
    denial = f"Delete project VPN connections failed in {REGION}"
    # Older amazon.aws versions omit the botocore cause. Require it with the CI image's pins.
    cause = ("(UnauthorizedOperation) when calling the DeleteVpnConnection operation" if os.environ.get("EGA_IN_CI_IMAGE")
             else "Failed to delete the VPN connection:")
    with inject("DeleteVpnConnection", None, "UnauthorizedOperation"):
        denied = run("VPN delete denied after switching transport", ROOT / "ansible/playbooks/teardown-aws.yml", denial, cause,
                     args=("-e", json.dumps({"tunnel": {**shared["tunnel"], "type": "direct-connect"}})))
        assert write_ops(denied) == ["DeleteVpnConnection"] * 2
        first, second = [p["VpnConnectionId"] for op, p in denied if op == "DeleteVpnConnection"]
        assert {first, second} == data["vpns"].keys()
        assert state()["vpns"][first]["State"] == "deleted" and state()["vpns"][second]["State"] == "available"

    # The first gateway succeeds on its third attempt. The denied gateway remains for the next teardown.
    with inject("DeleteCustomerGateway", "IncorrectState", "RequestLimitExceeded", None, "UnauthorizedOperation"):
        removed = run("wait for attachments, retry transient errors, report denial", teardown, "UnauthorizedOperation")
    for lookup, kind in (("DescribeVpnConnections", "vpn"), ("DescribeCustomerGateways", "cgw")):
        assert_project_filters(removed, lookup, kind)
    # The first VPN's attachment is still deleting, so the wait below must cover both.
    assert write_ops(removed) == ["DeleteVpnConnection"] + ["DeleteCustomerGateway"] * 4
    assert [p["VpnConnectionId"] for op, p in removed if op == "DeleteVpnConnection"] == [second]
    for op, params in removed:
        if op == "DescribeTransitGatewayAttachments":
            filters = {f["Name"]: f["Values"] for f in params["Filters"]}
            assert sorted(filters["resource-id"]) == sorted(data["vpns"])
    ids = [p["CustomerGatewayId"] for op, p in removed if op == "DeleteCustomerGateway"]
    assert ids[:3] == [ids[0]] * 3 and set(ids) == data["gateways"].keys()
    assert live_gateways() == [ids[-1]]
    assert state()["attachments"] == dict.fromkeys(data["vpns"], "deleted")
    assert all(v["State"] == "deleted" for v in state()["vpns"].values())
    cleanup = run("finish teardown after permission is restored", teardown)
    writes = [(op, p) for op, p in cleanup if not op.startswith("Describe")]
    assert writes == [("DeleteCustomerGateway", {"CustomerGatewayId": ids[-1]})]
    assert not live_gateways()

    provision_pair("reprovision while deleted VPNs are still listed")
    vpns = state()["vpns"]
    assert {ident for ident, v in vpns.items() if v["State"] == "deleted"} == data["vpns"].keys()
    assert len([v for v in vpns.values() if v["State"] == "available"]) == 2
    assert len(live_gateways()) == 2 and set(data["gateways"]).isdisjoint(live_gateways())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ega-vpn-") as directory:
        lifecycle(Path(directory))
    print("VPN lifecycle passed")
