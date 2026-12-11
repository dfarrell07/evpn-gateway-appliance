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

try:
    import boto3  # noqa: F401  (the amazon.aws modules run under ansible-playbook need it)
    from botocore.exceptions import ParamValidationError
    from botocore.session import get_session
    import yaml

    import ec2
except ImportError as error:
    sys.exit(f"{error}\nThe offline VPN check needs boto3 and the AWS CLI (awscli) in this Python and the amazon.aws "
             "Ansible collection. The CI image has them; for a host run (USE_IMAGE=0) install them first.")

if not __debug__:  # Every check below is an assert, which python -O or PYTHONOPTIMIZE removes.
    sys.exit("The offline VPN check is made of asserts: run it without -O or PYTHONOPTIMIZE.")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROJECT = "ega-test"
REGION = "us-west-2"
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


ANCHOR = "Wait for SSH on Workload"
CUT_VPN_INCLUDES = ("vpn_preflight.yml", "vpn.yml")
# The role sets its inventory-derived facts (region, on-prem prefixes) before the anchor.
CUT_KEPT_TASKS = ("Set AWS region",)


def cut_role_tasks(role_tasks):
    """The role's tasks this test runs: the fact tasks, the VPN includes and everything after the one task named ANCHOR.
    The result is a reconstructed sequence, not the shipped role's, so refuse to build it when the anchor is
    not found exactly once rather than run some other sequence."""
    anchors = [i for i, task in enumerate(role_tasks) if task.get("name") == ANCHOR]
    if len(anchors) != 1:
        raise RuntimeError(
            f"expected exactly one task named {ANCHOR!r} in ansible/roles/evpn_aws_infra/tasks/main.yml, found "
            f"{len(anchors)}. test/vpn/run.py cuts the role at that task: update ANCHOR to the task that now "
            "precedes the return routes, and check that the cut still matches the production order.")
    return [task for i, task in enumerate(role_tasks)
            if i > anchors[0] or task.get("name") in CUT_KEPT_TASKS
            or task.get("ansible.builtin.include_tasks") in CUT_VPN_INCLUDES]


def require_cut_refuses_a_missing_or_repeated_anchor():
    tasks = [{"name": ANCHOR}, {"ansible.builtin.include_tasks": "vpn.yml"}, {"name": "after"}]
    if [t.get("name") for t in cut_role_tasks(tasks)] != [None, "after"]:
        raise AssertionError("the cut did not keep the VPN include and the tasks after the anchor")
    for broken, label in ((tasks[1:], "missing"), (tasks + [{"name": ANCHOR}], "repeated")):
        try:
            cut_role_tasks(broken)
        except RuntimeError as error:
            if ANCHOR not in str(error):
                raise AssertionError(f"the {label}-anchor error does not name the task: {error}") from error
        else:
            raise AssertionError(f"the cut accepted a {label} anchor")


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


class Lab:
    """The controller-side fixture: the pair's inventory, the fake EC2 state and the ansible-playbook runner."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.fixtures = {}
        self.return_prefixes = []
        source = ROOT / "test/e2e/inventory/ipsec"
        onprem = yaml.safe_load((source / "hosts.yml").read_text())["all"]["children"]["onprem"]
        aws_bgp_asn = onprem["vars"]["evpn_aws_vpn_bgp_asn"]
        hosts = {}
        for ip, (host, cidrs) in PAIR.items():
            fixture = yaml.safe_load((source / f"host_vars/{host}.yml").read_text())
            tunnels = fixture["evpn_aws_vpn_tunnels"]
            bgp_asn = onprem["hosts"][host]["evpn_bgp_asn"]
            self.fixtures[ip] = dict(tunnels=tunnels, bgp_asn=bgp_asn)
            self.return_prefixes.append(f'{fixture["evpn_bgp_ip"]}/32')
            hosts[host] = dict(evpn_aws_vpn_customer_gateway_ip=ip,
                               evpn_bgp_ip=fixture["evpn_bgp_ip"], evpn_bgp_asn=bgp_asn,
                               evpn_aws_vpn_tunnels=[dict(inside_cidr=cidr) for cidr in cidrs],
                               expected_tunnels=tunnels, expected_aws_bgp_asn=aws_bgp_asn)
        self.secrets = [t["secret_preshared_key"] for h in self.fixtures.values() for t in h["tunnels"]]
        assert len(set(self.secrets)) == 4 and all(self.secrets)
        self.inventory = tmp / "inventory.yml"
        shared = dict(evpn_transport_type="aws_vpn", ansible_python_interpreter=sys.executable,
                      evpn_aws_admin_cidr="192.0.2.0/24", evpn_aws_ami="ami-test",
                      evpn_aws_project_name=PROJECT, evpn_aws_region=REGION,
                      # The transport preflight needs these for IPsec; 1300 is the ipsec lane's.
                      evpn_preflight_accept_internet_mode_limits=True, evpn_preflight_workload_mtu=1300)
        self.inventory.write_text(json.dumps({"all": {"vars": shared, "children": {"onprem": {"hosts": hosts}}}}))
        # Intercept botocore before transport; the dead endpoint also fences any unpatched client.
        (tmp / "sitecustomize.py").write_text(
            "import os, sys\n"
            "if os.path.basename(sys.argv[0]) == 'aws':\n"
            "    import awscli  # An aws CLI that bundles botocore selects it here.\n"
            "import time\n"  # The fake moves on per call, not over time. Every process shortens its waits, including
            "sleep = time.sleep\n"  # the modules and botocore waiters that run apart from ansible-playbook.
            "time.sleep = lambda seconds: sleep(min(seconds, 0.1))\n"
            "from botocore.client import BaseClient\n"
            "from ec2 import request\nBaseClient._make_api_call = request\n")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "ANSIBLE_"))}
        self.log = tmp / "ansible.log"
        self.calls = tmp / "calls.log"
        self.env.update(AWS_FAKE_DIR=str(tmp), AWS_FAKE_REGION=REGION, AWS_ENDPOINT_URL="http://127.0.0.1:9",
                        AWS_URL="http://127.0.0.1:9", AWS_EC2_METADATA_DISABLED="true",
                        AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull,
                        NO_PROXY="127.0.0.1", no_proxy="127.0.0.1",
                        ANSIBLE_CONFIG=str(ROOT / "ansible/ansible.cfg"), ANSIBLE_REMOTE_TEMP=str(tmp / "remote"),
                        ANSIBLE_HOME=str(tmp / "home"), ANSIBLE_LOG_PATH=str(self.log), ANSIBLE_PIPELINING="true",
                        ANSIBLE_ROLES_PATH=os.pathsep.join(map(str, [tmp / "roles", ROOT / "ansible/roles"])),
                        PYTHONPATH=os.pathsep.join(map(str, [tmp, HERE])), PYTHONDONTWRITEBYTECODE="1")
        collections = os.pathsep.join((str(Path.home() / ".ansible/collections"), "/usr/share/ansible/collections"))
        self.env["ANSIBLE_COLLECTIONS_PATH"] = os.environ.get("ANSIBLE_COLLECTIONS_PATH", collections)
        for credential in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
            self.env[credential] = os.urandom(16).hex()
            self.secrets.append(self.env[credential])
        self.path = tmp / "state.json"
        self.path.write_text(json.dumps(dict(gateways={}, vpns={}, attachments={}, routes={}, errors={}, fixtures=self.fixtures)))
        self.provision = HERE / "provision.yml"
        self.role = tmp / "roles/vpn_provision"

    def state(self):
        return json.loads(self.path.read_text())

    def live_gateways(self):
        return [ident for ident, g in self.state()["gateways"].items() if g["State"] != "deleted"]

    @contextmanager
    def restore_fixture(self):
        saved = self.path.read_text()
        try:
            yield
        finally:
            self.path.write_text(saved)

    @contextmanager
    def inject(self, action, *errors):
        data = self.state()
        data["errors"][action] = list(errors)
        self.path.write_text(json.dumps(data))
        try:
            yield
            assert not self.state()["errors"][action], f"{action} did not reach every injected response"
        finally:
            data = self.state()
            del data["errors"][action]
            self.path.write_text(json.dumps(data))

    def run(self, label, play, *failures, args=()):
        print(label, flush=True)
        self.log.write_text("")
        self.calls.write_text("")
        p = subprocess.run(["ansible-playbook", "-v", "-i", self.inventory, play, *args], env=self.env,
                           capture_output=True, text=True, timeout=300)
        out = p.stdout + p.stderr
        recorded = self.log.read_text()
        trace = self.calls.read_text()
        for name, content in (("output", out), ("Ansible log", recorded), ("AWS call log", trace)):
            assert not any(key in content for key in self.secrets), f"{label} leaked a secret in {name}"
        assert "PLAY RECAP" in out and "PLAY RECAP" in recorded, out[-2000:]
        events = [json.loads(line) for line in trace.splitlines()]
        if play == self.provision:
            assert_provision_polls(events)
        requests = [(op, params) for op, params, _ in events]
        for op, params in requests:
            if op == "CreateVpnConnection":
                ip = self.state()["gateways"][params["CustomerGatewayId"]]["IpAddress"]
                # Exact equality also rejects a caller-supplied PreSharedKey.
                assert params["Options"]["TunnelOptions"] == [
                    dict(PROFILE, TunnelInsideCidr=cidr) for cidr in PAIR[ip][1]], f"unexpected tunnel options for {ip}"
        if not failures:
            assert p.returncode == 0, out[-2000:]
        else:
            assert p.returncode != 0, f"{label}: unexpectedly succeeded"
            for message in failures:
                assert message in out, f"{label}: expected failure containing {message!r}\n{out[-2500:]}"
        return requests

    def require_refusal(self, count):
        assert len(self.state()["vpns"]) == count
        refused = self.run(f"refuse provisioning with {count} project VPN(s)", ROOT / "ansible/playbooks/provision-aws.yml",
                           "A project VPN already exists")
        assert_project_filters(refused)
        assert not write_ops(refused), "AWS write before refusal"

    def provision_pair(self, label):
        calls = self.run(label, self.provision)
        assert_project_filters(calls)
        routes = [p for op, p in calls if op == "CreateRoute"]
        assert routes == [
            {"RouteTableId": table, "DestinationCidrBlock": prefix, "TransitGatewayId": "tgw-1"}
            for table in ("rtb-workload", "rtb-infra")
            for prefix in self.return_prefixes
        ], f"expected workload then infra return routes, got {routes}"
        return_routes = ["CreateRoute"] * len(self.return_prefixes)
        assert write_ops(calls) == return_routes + ["CreateCustomerGateway", "CreateVpnConnection"] * 2 + return_routes

    def prepare_role(self):
        """Copy the shipped role and cut it down to the production return routes and VPN includes, in role order,
        skipping unrelated infrastructure. This runs a reconstructed sequence, not the whole shipped role; the cut
        is at the task named ANCHOR, and cut_role_tasks fails if that task is not found exactly once."""
        role = self.role
        shutil.copytree(ROOT / "ansible/roles/evpn_aws_infra", role)
        main = role / "tasks/main.yml"
        role_tasks = yaml.safe_load(main.read_text())
        included = {t.get("ansible.builtin.include_tasks"): t.get("when") for t in role_tasks}
        assert included.get("vpn_preflight.yml") == included.get("vpn.yml") == "evpn_transport_type == 'aws_vpn'"

        main.parent.chmod(0o755)  # the copy keeps the read-only source tree's modes
        main.unlink()
        main.write_text(json.dumps(cut_role_tasks(role_tasks)))


def stage_partial_failure(lab):
    """A VPN creation fails after one gateway exists; return that leftover gateway."""
    with lab.inject("CreateVpnConnection", "InternalError"):
        partial = lab.run("partial provisioning failure", lab.provision, "InternalError")
    assert [p["RouteTableId"] for op, p in partial if op == "CreateRoute"] == ["rtb-workload"] * len(lab.return_prefixes)
    assert write_ops(partial) == ["CreateRoute"] * len(lab.return_prefixes) + ["CreateCustomerGateway", "CreateVpnConnection"]
    assert_project_filters(partial)
    leftover, = lab.state()["gateways"]
    assert not lab.state()["vpns"]
    return leftover


def stage_rejected_readbacks(lab):
    """AWS answers with changed or missing tunnel options; provisioning must refuse to go on."""
    # A bad readback leaves exactly one VPN for the full playbook's preflight to find.
    with lab.restore_fixture():
        with patch.dict(lab.env, AWS_FAKE_WRONG_DH="1"):
            drifted = lab.run("reject changed DH on the second tunnel", lab.provision,
                              "AWS did not apply the requested VPN tunnel options")
        assert [p["RouteTableId"] for op, p in drifted if op == "CreateRoute"] == ["rtb-workload"] * len(lab.return_prefixes)
        # A VPN that is still pending must block provisioning too.
        fake = lab.state()
        vpn, = fake["vpns"].values()
        vpn["State"] = "pending"
        lab.path.write_text(json.dumps(fake))
        lab.require_refusal(1)
    with lab.restore_fixture(), patch.dict(lab.env, AWS_FAKE_MISSING_TUNNEL="1"):
        missing = lab.run("reject readback with only the first tunnel", lab.provision,
                          "AWS did not return both requested VPN tunnels")
        assert [p["RouteTableId"] for op, p in missing if op == "CreateRoute"] == ["rtb-workload"] * len(lab.return_prefixes)


def stage_retry_pair(lab, leftover):
    """Provisioning again after the failures builds the pair, reuses the leftover gateway and then refuses a third
    run. Return the state the later stages compare against."""
    lab.provision_pair("retry provisioning the pair")
    assert any("ok: [localhost]" in line and "rtb-workload" in line and "(RouteAlreadyExists)" in line
               for line in lab.log.read_text().splitlines()), "expected the duplicate workload route to be reported unchanged"
    data = lab.state()
    assert len(data["gateways"]) == len(data["vpns"]) == 2
    assert {g["IpAddress"] for g in data["gateways"].values()} == set(lab.fixtures)
    assert {v["CustomerGatewayId"] for v in data["vpns"].values()} == set(data["gateways"])
    assert leftover in data["gateways"]
    for vpn in data["vpns"].values():
        gateway = data["gateways"][vpn["CustomerGatewayId"]]
        ip = gateway["IpAddress"]
        assert int(gateway["BgpAsn"]) == lab.fixtures[ip]["bgp_asn"]
        assert gateway["Type"] == "ipsec.1" and gateway["DeviceName"] == f"{PROJECT}-cgw-{ip}"
        assert vpn["Type"] == "ipsec.1" and vpn["Options"]["StaticRoutesOnly"] is False
        for obj, kind in ((gateway, "cgw"), (vpn, "vpn")):
            assert {t["Key"]: t["Value"] for t in obj["Tags"]} == {"Project": PROJECT, "Name": f"{PROJECT}-{kind}-{ip}"}

    lab.require_refusal(2)
    return data


def stage_tunnel_wait(lab):
    """The shipped tunnel status check waits for every tunnel. Fewer retries keep the failing case short."""
    # evpn_aws_infra/tasks/vpn_status.yml has one retries line, which this rewrites.
    status = lab.role / "tasks/vpn_status.yml"
    text = status.read_text()
    assert text.count("retries: 30\n") == 1, "vpn_status.yml must have exactly one `retries: 30` line for this test to shorten"
    status.unlink()
    status.write_text(text.replace("retries: 30\n", "retries: 2\n"))
    tunnel = next(iter(lab.fixtures.values()))["tunnels"][1]["outside_ip"]
    for label, polls, failures in (
            ("wait for a tunnel to come UP", 1, ()),
            ("reject one tunnel DOWN", 100, ("Every appliance's two AWS VPN tunnels must be UP", f"{tunnel} DOWN"))):
        with lab.restore_fixture():
            lab.path.write_text(json.dumps(dict(lab.state(), down_tunnels={tunnel: polls})))
            polled = lab.run(label, HERE / "status.yml", *failures)
            assert len(polled) > 1 and {op for op, _ in polled} == {"DescribeVpnConnections"}
            assert_project_filters(polled, state=["available"])


def stage_handoff(lab, data):
    """Exercise the shipped assignment on both hosts, stopping before deploy changes any host."""
    deploy = yaml.safe_load((ROOT / "ansible/playbooks/deploy.yml").read_text())
    handoff, = [play for play in deploy if play.get("name") == "Check and load the IPsec handoff"]
    verify = {"name": "Verify each appliance handoff", "hosts": "onprem", "gather_facts": False,
              "tasks": [{"name": "Compare both tunnels and keys", "no_log": True,
                         "ansible.builtin.assert": {"that": [
                             "evpn_aws_vpn_bgp_asn == expected_aws_bgp_asn",
                             "evpn_aws_vpn_tunnels == expected_tunnels",
                         ]}}]}
    (lab.tmp / "handoff.yml").write_text(json.dumps([handoff, verify]))
    handoff_calls = lab.run("per-appliance handoff", lab.tmp / "handoff.yml")
    assert {op for op, _ in handoff_calls} == {"DescribeVpnConnections", "DescribeCustomerGateways", "DescribeTransitGateways"}
    for op, params in handoff_calls:
        if op == "DescribeCustomerGateways":
            assert sorted(params["CustomerGatewayIds"]) == sorted(data["gateways"])
    assert_project_filters(handoff_calls, state=["available"])


def stage_denied_vpn_delete(lab, data):
    """Teardown after a transport switch stops at a denied VPN delete."""
    denial = f"Delete project VPN connections failed in {REGION}"
    # Older amazon.aws versions omit the botocore cause. Require it with the CI image's pins.
    cause = ("(UnauthorizedOperation) when calling the DeleteVpnConnection operation" if os.environ.get("EGA_IN_CI_IMAGE")
             else "Failed to delete the VPN connection:")
    with lab.inject("DeleteVpnConnection", None, "UnauthorizedOperation"):
        denied = lab.run("VPN delete denied after switching transport", ROOT / "ansible/playbooks/teardown-aws.yml", denial, cause,
                         args=("-e", "evpn_transport_type=direct-connect"))
        assert write_ops(denied) == ["DeleteVpnConnection"] * 2
        first, second = [p["VpnConnectionId"] for op, p in denied if op == "DeleteVpnConnection"]
        assert {first, second} == data["vpns"].keys()
        assert lab.state()["vpns"][first]["State"] == "deleted" and lab.state()["vpns"][second]["State"] == "available"
    return second


def stage_teardown(lab, data, second):
    """Teardown waits for attachments, retries transient errors, reports a denied gateway delete and finishes once
    permission is restored."""
    teardown = HERE / "teardown.yml"
    # The first gateway succeeds on its third attempt. The denied gateway remains for the next teardown.
    with lab.inject("DeleteCustomerGateway", "IncorrectState", "RequestLimitExceeded", None, "UnauthorizedOperation"):
        removed = lab.run("wait for attachments, retry transient errors, report denial", teardown, "UnauthorizedOperation")
    for lookup, kind in (("DescribeVpnConnections", "vpn"), ("DescribeCustomerGateways", "cgw")):
        assert_project_filters(removed, lookup, kind)
    # The first VPN's attachment is still deleting, so the wait below must cover both.
    assert write_ops(removed) == ["DeleteVpnConnection"] + ["DeleteCustomerGateway"] * 4
    assert [p["VpnConnectionId"] for op, p in removed if op == "DeleteVpnConnection"] == [second]
    ids = [p["CustomerGatewayId"] for op, p in removed if op == "DeleteCustomerGateway"]
    assert ids[:3] == [ids[0]] * 3 and set(ids) == data["gateways"].keys()
    assert lab.live_gateways() == [ids[-1]]
    assert lab.state()["attachments"] == dict.fromkeys(data["vpns"], "deleted")
    assert all(v["State"] == "deleted" for v in lab.state()["vpns"].values())
    # Resume with both VPNs already deleted but the attachments still draining.
    lab.path.write_text(json.dumps(dict(lab.state(), attachments=dict.fromkeys(data["vpns"], "deleting"),
                                       attachment_polls=0)))
    cleanup = lab.run("finish teardown after permission is restored", teardown)
    for calls in (removed, cleanup):
        polls = [p for op, p in calls if op == "DescribeTransitGatewayAttachments"]
        assert len(polls) >= 3, "expected another attachment poll after the injected delay"
        for params in polls:
            filters = params["Filters"]
            assert list(params) == ["Filters"] and len(filters) == 2
            assert {f["Name"]: sorted(f["Values"]) for f in filters} == {
                "resource-type": ["vpn"], "resource-id": sorted(data["vpns"]),
            }
    writes = [(op, p) for op, p in cleanup if not op.startswith("Describe")]
    assert writes == [("DeleteCustomerGateway", {"CustomerGatewayId": ids[-1]})]
    assert lab.state()["attachments"] == dict.fromkeys(data["vpns"], "deleted")
    assert not lab.live_gateways()


def stage_reprovision(lab, data):
    """Provisioning again works while the deleted VPNs are still listed."""
    lab.provision_pair("reprovision while deleted VPNs are still listed")
    vpns = lab.state()["vpns"]
    assert {ident for ident, v in vpns.items() if v["State"] == "deleted"} == data["vpns"].keys()
    assert len([v for v in vpns.values() if v["State"] == "available"]) == 2
    assert len(lab.live_gateways()) == 2 and set(data["gateways"]).isdisjoint(lab.live_gateways())


def require_host_tools(env):
    """Fail with the missing prerequisite instead of a traceback or an Ansible error halfway through."""
    missing = [tool for tool in ("ansible-playbook", "ansible-galaxy", "aws") if not shutil.which(tool)]
    if not missing:
        listed = subprocess.run(["ansible-galaxy", "collection", "list", "amazon.aws"], env=env,
                                capture_output=True, text=True, timeout=60)
        if "amazon.aws" not in listed.stdout:
            missing.append("the amazon.aws Ansible collection")
    if missing:
        sys.exit(f"The offline VPN check needs {', '.join(missing)}. The CI image has them; "
                 "for a host run (USE_IMAGE=0) install boto3, awscli and the amazon.aws collection first.")


def lifecycle(tmp):
    lab = Lab(tmp)
    require_host_tools(lab.env)
    require_fake_checks_names(lab.env)
    require_cut_refuses_a_missing_or_repeated_anchor()
    lab.prepare_role()
    leftover = stage_partial_failure(lab)
    stage_rejected_readbacks(lab)
    data = stage_retry_pair(lab, leftover)
    stage_tunnel_wait(lab)
    stage_handoff(lab, data)
    second = stage_denied_vpn_delete(lab, data)
    stage_teardown(lab, data, second)
    stage_reprovision(lab, data)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ega-vpn-") as directory:
        lifecycle(Path(directory))
    print("VPN lifecycle passed")
