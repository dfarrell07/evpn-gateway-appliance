#!/usr/bin/env python3
"""Health check cases against canned command output: a healthy fabric must pass and each single fault must fail the
check that covers it. run.py plays play.yml once per case. The `podman`, `wg`, `ip`, `ipsec` and `ping` symlinks it
creates run this file as those commands, answering from the case's state (FAKE_STATE).

The roles run from a temporary copy whose polls retry once, so a failing case does not wait out the retries, and with
/etc/ipsec.d moved under that directory.
"""

import concurrent.futures
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ANSIBLE = os.path.join(HERE, "..", "..", "ansible")
A, B, RELAY, RELAY2 = "10.44.44.1", "10.44.44.5", "10.100.0.1", "10.100.0.2"
WORKLOAD, WORKLOAD2 = "10.200.0.1", "10.200.0.2"
WG_RELAY = "10.44.44.2"
AWS = ["169.254.10.1", "169.254.11.1"]  # The AWS ends of the two tunnels' inside networks.
OUTSIDE = ["203.0.113.1", "203.0.113.2"]
IPSEC_CONF = "".join("conn ega-aws-%d\n  right=%s\n  leftinterface-ip=%s2/30\n" % (n + 1, OUTSIDE[n], AWS[n][:-1])
                     for n in (0, 1))
HOSTS = {
    "onprem": {"appliance": {"evpn_bgp_ip": A, "evpn_bgp_asn": 65044}, "appliance2": {"evpn_bgp_ip": B, "evpn_bgp_asn": 65045}},
    "cloud_infra": {"relay": {"evpn_bgp_ip": RELAY, "evpn_wireguard_tunnel_ip": WG_RELAY + "/24", "evpn_bgp_asn": 65100},
                    "relay2": {"evpn_bgp_ip": RELAY2, "evpn_bgp_asn": 65101}},
    "cloud_workload": {"workload": {"evpn_bgp_ip": WORKLOAD}, "workload2": {"evpn_bgp_ip": WORKLOAD2}},
}
STRETCHES = [{"vlan": v, "name": "vlan%d" % v, "subnet": "10.42.%d.0/24" % n, "onprem_gateway": "10.42.%d.1" % n}
             for n, v in ((1, 100), (2, 200))]
UP = {"state": "Established", "pfxRcd": 3}


def segment(*flags, type4=True):
    """A pair's Ethernet Segment on the first appliance; FRR gives the peer a dfPreference once its Type-4 route arrives."""
    return {"flags": list(flags), "vteps": [{"vtep": B, "nexthopId": 1, **({"dfPreference": 32767} if type4 else {})}]}


def case(name, target, transport, want=None, pair=False, strict=False, **faults):
    """One host's checks on a healthy fabric with the faults applied. want is the check that must fail, by its task
    name without the HEALTH prefix. A fault replaces one entry of the state; in a dict it replaces the given keys, or
    with None removes them."""
    relay = target.startswith("relay")
    if relay:
        peers = ([A, B] if pair else [A])
        # With IPsec the appliances are EVPN-only peers.
        bgp = ([] if transport == "aws_vpn" else peers) + [WORKLOAD, WORKLOAD2]
        evpn = peers + [WORKLOAD, WORKLOAD2]
    else:
        bgp = AWS if transport == "aws_vpn" else [WG_RELAY] if transport == "wireguard" else [RELAY, RELAY2] if pair else [RELAY]
        evpn = []
    state = {
        "containers": "frr", "wg": "peer: x\n  latest handshake: 5 seconds ago", "vxlan": "", "vxlan_rc": 0,
        "bgp": {p: UP for p in bgp}, "evpn": {p: UP for p in evpn},
        "es": [segment("local", "remote", "operUp")] if pair else [],
        "sas": {"ega-aws-1": OUTSIDE[0], "ega-aws-2": OUTSIDE[1]}, "sas_rc": 0,
        "vteps": {vni: ([B] if pair else []) + [WORKLOAD, WORKLOAD2] for vni in ("10100", "10200")},
        "vnis": {"10100": True, "10200": True}, "ping": {WORKLOAD: "0", WORKLOAD2: "0"},
    }
    for key, value in faults.items():
        if isinstance(value, dict):
            state[key] = {k: v for k, v in {**state[key], **value}.items() if v is not None}
        else:
            state[key] = value
    # AWS's own tunnel telemetry (evpn_aws_infra's vpn_status) needs an AWS account.
    extra = {"target": target, "evpn_transport_type": transport, "evpn_health_check_workload": strict, "evpn_aws_vpn_health_check": False,
             "evpn_bgp_workload_asn": 65200, "evpn_trunk_interface": "trunk0", "evpn_stretches": STRETCHES}
    hosts = copy.deepcopy(HOSTS)
    if not pair:
        del hosts["onprem"]["appliance2"], hosts["cloud_infra"]["relay2"]
    return dict(name=name, want=want, state=state, extra=extra, hosts=hosts)


DOWN, NO_ROUTES = {"state": "Active", "pfxRcd": 3}, {"state": "Established", "pfxRcd": 0}
FRR = "FRR container is running"
ONPREM_PEER = "Every on-prem peer is established and advertising EVPN prefixes"
WORKLOAD_PEER = "Every workload peer is established and advertising EVPN prefixes"
NO_VXLAN = "No VXLAN interfaces on relay"
ES = "Ethernet Segment is up and shared with the peer appliance"
VNI = "Every stretch's VNI is up"
WG = "WireGuard interface is up"
BGP = "BGP session to infra is Established"
SAS = "Both AWS VPN tunnels have an established Child SA"
UNDERLAY = "Both AWS underlay BGP peers are Established"
VTEP = "the peer appliance and a workload VTEP are remote VTEPs per VNI"
LOSS = "Record loss and RTT to each workload VTEP"
DC, VPN = "direct-connect", "aws_vpn"

CASES = [
    case("relay, WireGuard", "relay", "wireguard"),
    case("relay, a routed pair", "relay", DC, pair=True),
    case("relay, IPsec", "relay", VPN),
    case("relay, strict", "relay", DC, strict=True),
    # The default checks run before any workload is attached, so its sessions are not judged.
    case("relay, workload down but not strict", "relay", DC, bgp={WORKLOAD: DOWN}, evpn={WORKLOAD: DOWN}),
    case("relay, FRR not running", "relay", DC, FRR, containers=""),
    case("relay, no WireGuard handshake", "relay", "wireguard", WG, wg="peer: x"),
    case("relay, WireGuard BGP session down", "relay", "wireguard", ONPREM_PEER, bgp={A: DOWN}),
    case("relay, EVPN session down", "relay", DC, ONPREM_PEER, evpn={A: DOWN}),
    case("relay, no EVPN routes from the appliance", "relay", DC, ONPREM_PEER, evpn={A: NO_ROUTES}),
    case("relay, IPsec appliance missing", "relay", VPN, ONPREM_PEER, evpn={A: None}),
    case("relay, first appliance of a pair down", "relay", DC, ONPREM_PEER, pair=True, evpn={A: DOWN}),
    case("relay, second appliance down", "relay", DC, ONPREM_PEER, pair=True, evpn={B: DOWN}),
    case("relay, strict, workload BGP down", "relay", DC, WORKLOAD_PEER, strict=True, bgp={WORKLOAD: DOWN}),
    case("relay, strict, workload EVPN down", "relay", DC, WORKLOAD_PEER, strict=True, evpn={WORKLOAD: DOWN}),
    case("relay, strict, no EVPN routes from the workload", "relay", DC, WORKLOAD_PEER, strict=True, evpn={WORKLOAD: NO_ROUTES}),
    case("relay, strict, no EVPN routes from the second workload node", "relay", DC, WORKLOAD_PEER, strict=True, evpn={WORKLOAD2: NO_ROUTES}),
    case("relay, a VXLAN interface", "relay", DC, NO_VXLAN, vxlan="9: vxlan10100: <UP>"),
    case("relay, unreadable interfaces", "relay", DC, NO_VXLAN, vxlan_rc=1),
    case("appliance, WireGuard", "appliance", "wireguard"),
    case("appliance, IPsec", "appliance", VPN),
    case("appliance, a strict pair", "appliance", DC, pair=True, strict=True),
    case("appliance, no remote VTEPs but not strict", "appliance", DC, vteps={"10100": [], "10200": []}),
    case("appliance, FRR not running", "appliance", DC, FRR, containers=""),
    case("appliance, no WireGuard handshake", "appliance", "wireguard", WG, wg="peer: x"),
    case("appliance, relay session down", "appliance", DC, BGP, bgp={RELAY: DOWN}),
    case("appliance, first relay of a pair down", "appliance", DC, BGP, pair=True, bgp={RELAY: DOWN}),
    case("appliance, second relay down", "appliance", DC, BGP, pair=True, bgp={RELAY2: DOWN}),
    # The peer's routes go with the relays, and the failure must still name the relays.
    case("appliance, both relays down", "appliance", DC, BGP, pair=True, bgp={RELAY: DOWN, RELAY2: DOWN}, es=[{"flags": ["local", "operUp"]}]),
    case("appliance, no local Ethernet Segment", "appliance", DC, ES, pair=True, es=[segment("remote", "operUp")]),
    case("appliance, Ethernet Segment down", "appliance", DC, ES, pair=True, es=[segment("local", "remote")]),
    case("appliance, Ethernet Segment without the peer appliance", "appliance", DC, ES, pair=True, es=[{"flags": ["local", "operUp"]}]),
    case("appliance, no Type-4 route from the peer appliance", "appliance", DC, ES, pair=True, es=[segment("local", "remote", "operUp", type4=False)]),
    *[case("appliance, stretch %s without its VNI" % v, "appliance", DC, VNI, vnis={v: None}) for v in ("10100", "10200")],
    case("appliance, a stretch whose VXLAN port is down", "appliance", DC, VNI, vnis={"10200": False}),
    *[case("appliance, strict, stretch %s without remote VTEPs" % v, "appliance", DC, VTEP, strict=True, vteps={v: []}) for v in ("10100", "10200")],
    case("appliance, strict pair, one workload node down", "appliance", DC, pair=True, strict=True, vteps={v: [B, WORKLOAD] for v in ("10100", "10200")}),
    case("appliance, strict pair, the peer appliance is not a remote VTEP", "appliance", DC, VTEP, pair=True, strict=True, vteps={"10200": [WORKLOAD, WORKLOAD2]}),
    case("appliance, strict pair, no workload VTEP", "appliance", DC, VTEP, pair=True, strict=True, vteps={"10100": [B]}),
    case("appliance, strict, workload VTEPs known only from type-2 routes", "appliance", DC, VTEP, strict=True,
         vteps={"10100": [(WORKLOAD, "-"), (WORKLOAD2, "-")]}),
    case("appliance, strict pair, the peer appliance known only from type-2 routes", "appliance", DC, VTEP, pair=True, strict=True,
         vteps={"10100": [(B, "-"), WORKLOAD]}),
    case("appliance, workload VTEP unreachable", "appliance", "wireguard", LOSS, ping={WORKLOAD: "100"}),
    case("appliance, second workload VTEP unreachable over IPsec", "appliance", VPN, LOSS, ping={WORKLOAD2: "100"}),
    *[case("appliance, %s without a Child SA" % c, "appliance", VPN, SAS, sas={c: None}) for c in ("ega-aws-1", "ega-aws-2")],
    # An operator's own connection to the same AWS endpoint.
    case("appliance, another connection's Child SA", "appliance", VPN, SAS, sas={"ega-aws-2": None, "office": OUTSIDE[1]}),
    case("appliance, a Child SA with a former AWS endpoint", "appliance", VPN, SAS, sas={"ega-aws-2": "203.0.113.9"}),
    case("appliance, unreadable Child SAs", "appliance", VPN, SAS, sas_rc=1),
    case("appliance, one AWS underlay session down", "appliance", VPN, UNDERLAY, bgp={AWS[1]: DOWN}),
    case("appliance, one AWS underlay peer missing", "appliance", VPN, UNDERLAY, bgp={AWS[1]: None}),
    case("appliance, an unexpected underlay peer", "appliance", VPN, UNDERLAY, bgp={"169.254.12.1": UP}),
]


def fake(name, args):
    """Answer one read-only command as the health checks run it, or fail on any other."""
    state = json.loads(os.environ["FAKE_STATE"])
    line = " ".join(args)
    bgp_vni = re.fullmatch(r"exec frr vtysh -c show bgp l2vpn evpn vni (\d+) json", line)
    vni = re.fullmatch(r"exec frr vtysh -c show evpn vni (\d+)( json)?", line)
    if name == "podman" and line.startswith("ps ") and line.endswith("--filter name=^frr$"):
        print(state["containers"])
    elif name == "podman" and line == "exec frr vtysh -c show bgp summary json":
        print(json.dumps({"ipv4Unicast": {"peers": state["bgp"]}}))
    elif name == "podman" and line == "exec frr vtysh -c show bgp l2vpn evpn summary json":
        print(json.dumps({"peers": state["evpn"]}))
    elif name == "podman" and line == "exec frr vtysh -c show evpn es detail json":
        print(json.dumps(state["es"]))
    elif name == "podman" and bgp_vni:
        up = state["vnis"].get(bgp_vni[1])
        print(json.dumps({} if up is None else {"vni": int(bgp_vni[1]), "inKernel": str(up)}))
    elif vni:
        # A VTEP is an address, or an (address, flood) pair for one FRR knows only from type-2 routes (flood "-").
        vteps = [(v, "HER") if isinstance(v, str) else v for v in state["vteps"][vni[1]]]
        print(json.dumps({"vni": int(vni[1]), "remoteVteps": [{"ip": ip, "flood": flood} for ip, flood in vteps]}))
    elif name == "wg" and line == "show wg0":
        print(state["wg"])
    elif name == "ip" and line == "-o link show type vxlan":
        print(state["vxlan"])
        return state["vxlan_rc"]
    elif name == "ipsec" and line == "trafficstatus":
        for n, (conn, aws) in enumerate(state["sas"].items()):
            print("006 #%d: \"%s\", type=ESP, add_time=1, inBytes=0, outBytes=0, maxBytes=2^63B, id='%s'" % (n + 2, conn, aws))
        return state["sas_rc"]
    elif name == "ping" and args[-1] in state["ping"]:
        print("20 packets transmitted, 20 received, %s%% packet loss, time 1ms" % state["ping"][args[-1]])
    else:
        sys.exit("fake %s: unexpected arguments: %s" % (name, line))
    return 0


def play(tmp, c):
    """Run the case; return (rc, the failed task's name, output)."""
    env = dict(os.environ, PATH=os.path.join(tmp, "bin") + os.pathsep + os.environ["PATH"], ANSIBLE_NOCOLOR="1",
               ANSIBLE_STDOUT_CALLBACK="default", ANSIBLE_ROLES_PATH=os.path.join(tmp, "roles"),
               ANSIBLE_COLLECTIONS_PATH=os.pathsep.join([os.path.expanduser("~/.ansible/collections"), "/usr/share/ansible/collections",
                                                         os.environ.get("ANSIBLE_COLLECTIONS_PATH", "")]),
               ANSIBLE_HOME=os.path.join(tmp, "home"), ANSIBLE_REMOTE_TEMP=os.path.join(tmp, "home", "tmp"),
               FAKE_STATE=json.dumps(c["state"]))
    with tempfile.NamedTemporaryFile("w", suffix=".json", dir=tmp) as inventory:
        json.dump({"all": {"vars": {"ansible_connection": "local", "ansible_python_interpreter": sys.executable},
                           "children": {g: {"hosts": h} for g, h in c["hosts"].items()}}}, inventory)
        inventory.flush()
        p = subprocess.run(["ansible-playbook", "-i", inventory.name, os.path.join(HERE, "play.yml"), "-e", json.dumps(c["extra"])],
                           env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    out = p.stdout + p.stderr
    task = ""
    for line in p.stdout.splitlines():
        if line.startswith("TASK ["):
            task = line
        elif line.startswith(("fatal: ", "failed: ")):
            break
    return p.returncode, task, out


def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.mkdir(os.path.join(tmp, "bin"))
        for name in ("podman", "wg", "ip", "ipsec", "ping"):
            os.symlink(os.path.abspath(__file__), os.path.join(tmp, "bin", name))
        with open(os.path.join(tmp, "ega-aws.conf"), "w") as f:
            f.write(IPSEC_CONF)
        shutil.copytree(os.path.join(ANSIBLE, "roles"), os.path.join(tmp, "roles"))
        for role in ("evpn_cloud_infra", "evpn_onprem_appliance"):
            tasks = os.path.join(tmp, "roles", role, "tasks")
            for name in os.listdir(tasks):
                path = os.path.join(tasks, name)
                with open(path) as f:
                    text = f.read()
                text = re.sub(r"(?m)^( *)retries: \d+$", r"\1retries: 1", text)
                text = re.sub(r"(?m)^( *)delay: \d+$", r"\1delay: 0", text).replace("/etc/ipsec.d/", tmp + "/")
                os.chmod(path, 0o644)
                with open(path, "w") as f:
                    f.write(text)
        with concurrent.futures.ThreadPoolExecutor(min(8, os.cpu_count())) as pool:
            results = list(pool.map(lambda c: play(tmp, c), CASES))
    failed = 0
    for c, (rc, task, out) in zip(CASES, results):
        # A poll that a healthy fabric does not satisfy would wait out its retries on every run.
        if c["want"] is None:
            bad = rc != 0 or "RETRYING" in out
        else:
            bad = rc == 0 or not any(prefix + c["want"] in task for prefix in ("HEALTH: ", "HEALTH [infra]: ", "HEALTH [onprem]: "))
        failed += bad
        print("%s %s" % ("FAIL" if bad else "ok  ", c["name"]))
        if bad:
            print("  want %s, rc=%d\n%s" % (c["want"] or "success", rc, out[-3000:]))
    print("%d of %d cases failed" % (failed, len(CASES)))
    return 1 if failed else 0


if __name__ == "__main__":
    NAME = os.path.basename(sys.argv[0])
    sys.exit(main() if NAME == "run.py" else fake(NAME, sys.argv[1:]))
