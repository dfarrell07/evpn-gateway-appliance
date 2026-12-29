#!/usr/bin/env python3
"""Play the relay and appliance health checks against canned command output: a healthy fabric must pass on each
transport, and each single fault must fail the check that covers it."""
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
APPLIANCE, PEER, RELAY, RELAY2 = "10.44.44.1", "10.44.44.5", "10.100.0.1", "10.100.0.2"
WG_RELAY, WORKLOAD, WORKLOAD2 = "10.44.44.2", "10.200.0.1", "10.200.0.2"
AWS, OUTSIDE = ("169.254.10.1", "169.254.11.1"), ("203.0.113.1", "203.0.113.2")
WIREGUARD, IPSEC, DX = "wireguard", "aws_vpn", "direct-connect"

# The commands the checks run, as the keys of a case's canned answers.
SHOW = "podman exec frr vtysh -c show "
FRR, WG, VXLAN, SAS = "podman ps --format {{.Names}} --filter name=^frr$", "wg show wg0", "ip -o link show type vxlan", "ipsec trafficstatus"
BGP, EVPN, ES = SHOW + "bgp summary json", SHOW + "bgp l2vpn evpn summary json", SHOW + "evpn es detail json"
VNI, VTEPS = SHOW + "bgp l2vpn evpn vni %d json", SHOW + "evpn vni %d"
FDB, MACS = "bridge -j fdb show dev vxlan%d", SHOW + "evpn mac vni %d json"
HOST, GONE = "02:00:00:00:00:77", "02:00:00:00:00:88"
PING = "ping -q -c 20 -i 0.2 -W 2 -I " + APPLIANCE + " %s"


def sessions(*peers, down=(), empty=()):
    """The peers as both BGP summaries show them: per address family, and at the top for EVPN alone."""
    answer = {"peers": {p: {"state": "Active" if p in down else "Established", "pfxRcd": 0 if p in empty else 3} for p in peers}}
    return {"ipv4Unicast": answer, **answer}


def segment(*flags, **peer):
    """The pair's Ethernet Segment; FRR gives the peer a dfPreference once its Type-4 route arrives."""
    return [{"flags": list(flags), "vteps": [{"vtep": PEER, **peer}]}]


def vni(number, **state):
    """bgpd's view of a stretch's VNI, up unless the fault says otherwise."""
    return {"vni": number, "inKernel": "True", "importRts": ["65100:%d" % number], "sviInterface": f"trunk.{number - 10000}", **state}


def fdb(*macs):
    """The kernel's entries on a VXLAN device: per MAC the bridge's two and the device's own, extern_learn when FRR installed them,
    then the flood entry and the bridge's own address."""
    entries = [e for mac in macs for e in (
        {"mac": mac, "vlan": 1, "flags": ["extern_learn"], "master": "br0", "state": ""},
        {"mac": mac, "flags": ["extern_learn"], "master": "br0", "state": ""},
        {"mac": mac, "dst": WORKLOAD, "flags": ["self", "extern_learn"], "state": ""})]
    return entries + [{"mac": "00:00:00:00:00:00", "dst": WORKLOAD, "flags": ["self"], "state": "permanent"},
                      {"mac": "96:f8:37:a6:db:3d", "flags": [], "master": "br0", "state": "permanent"}]


def macs(*known):
    """zebra's remote MACs for a VNI; with none it prints an empty object."""
    return {"numMacs": len(known), "macs": {mac: {"type": "remote", "remoteVtep": WORKLOAD} for mac in known}} if known else {}


def vteps(**flood):
    """A VNI's remote VTEPs; FRR floods to one ("HER") once its Type-3 route arrives, else shows "-"."""
    return "\n".join(["Remote VTEPs for this VNI:", *(f"  {ip} flood: {flood.get(name, 'HER')}" for name, ip in (("peer", PEER), ("workload", WORKLOAD)))])


def sas(*conns):
    return "\n".join(f"006 #{n}: \"{conn}\", type=ESP, id='{aws}'" for n, (conn, aws) in enumerate(conns))


def relay(transport, *appliances):
    return {FRR: "frr", **(HANDSHAKE if transport == WIREGUARD else {}), VXLAN: "",
            BGP: sessions(*([] if transport == IPSEC else appliances), WORKLOAD, WORKLOAD2), EVPN: sessions(*appliances, WORKLOAD, WORKLOAD2)}


def appliance(*peers):
    return {FRR: "frr", BGP: sessions(*peers), SAS: sas(*zip(("ega-aws-1", "ega-aws-2"), OUTSIDE)),
            **{VNI % n: vni(n) for n in (10100, 10200)},
            **{VTEPS % n: vteps() for n in (10100, 10200)},
            FDB % 10100: fdb(HOST), MACS % 10100: macs(HOST), FDB % 10200: fdb(), MACS % 10200: macs()}


# Only a WireGuard appliance or relay has wg0, only a pair has an Ethernet Segment, and only WireGuard and IPsec measure loss:
# a check that runs anywhere else meets an unexpected command.
HANDSHAKE = {WG: "latest handshake: 5 seconds ago"}
PINGS = {PING % w: "20 packets transmitted, 20 received, 0% packet loss, time 1ms" for w in (WORKLOAD, WORKLOAD2)}

# Role, transport, appliances and relays, and the answers of a healthy fabric.
WG_RELAY_UP = "evpn_cloud_infra", WIREGUARD, 1, relay(WIREGUARD, APPLIANCE)
DX_RELAY_UP = "evpn_cloud_infra", DX, 2, relay(DX, APPLIANCE, PEER)
IPSEC_RELAY_UP = "evpn_cloud_infra", IPSEC, 1, relay(IPSEC, APPLIANCE)
WG_UP = "evpn_onprem_appliance", WIREGUARD, 1, {**appliance(WG_RELAY), **HANDSHAKE, **PINGS}
PAIR_UP = "evpn_onprem_appliance", DX, 2, {**appliance(RELAY, RELAY2), ES: segment("local", "remote", "operUp", dfPreference=32767)}
IPSEC_UP = "evpn_onprem_appliance", IPSEC, 1, {**appliance(*AWS), **PINGS}

NO_FRR, NO_HANDSHAKE = "FRR container is running", "WireGuard interface is up"
ONPREM, CLOUD = "Every on-prem peer is established", "Every workload peer is established"
SESSION, DEAD_VNI, SHARED = "BGP session to infra", "Every stretch's VNI is up", "Ethernet Segment is up and shared"
STALE = "No forwarding entry for a host FRR does not know"
CHILD_SAS, UNDERLAY, LOSS = "Both AWS VPN tunnels", "Both AWS underlay BGP peers", "Record loss and RTT"

# Name, healthy fabric, the fault's answers, the check that must fail, strict mode, stretches, ansible-playbook --check.
CASES = [
    ("WireGuard relay", WG_RELAY_UP, {}, None),
    ("relay of a pair, strict", DX_RELAY_UP, {}, None, True),
    ("IPsec relay", IPSEC_RELAY_UP, {}, None),
    ("relay without stretches", DX_RELAY_UP, {EVPN: sessions(APPLIANCE, PEER, empty=[APPLIANCE, PEER])}, None, False, 0),
    # A dry run must still read the fabric: the checks change nothing.
    ("relay under --check", DX_RELAY_UP, {}, None, True, 2, True),
    ("relay under --check, a session down", DX_RELAY_UP, {BGP: sessions(WORKLOAD, WORKLOAD2, down=[WORKLOAD2])}, CLOUD, True, 2, True),
    ("relay FRR stopped under --check", DX_RELAY_UP, {FRR: ""}, NO_FRR, False, 2, True),
    ("relay without a handshake under --check", WG_RELAY_UP, {WG: "peer: x"}, NO_HANDSHAKE, False, 2, True),
    ("relay session to an appliance down under --check", WG_RELAY_UP, {BGP: sessions(APPLIANCE, WORKLOAD, WORKLOAD2, down=[APPLIANCE])}, ONPREM, False, 2, True),
    ("a VXLAN interface on the relay under --check", DX_RELAY_UP, {VXLAN: "9: vxlan10100: <UP>"}, "No VXLAN interfaces", False, 2, True),
    ("appliance FRR stopped under --check", PAIR_UP, {FRR: ""}, NO_FRR, False, 2, True),
    ("second relay down under --check", PAIR_UP, {BGP: sessions(RELAY, RELAY2, down=[RELAY2])}, SESSION, False, 2, True),
    ("second underlay session down under --check", IPSEC_UP, {BGP: sessions(*AWS, down=[AWS[1]])}, UNDERLAY, False, 2, True),
    ("pair under --check", PAIR_UP, {}, None, True, 2, True),
    ("WireGuard appliance under --check", WG_UP, {}, None, True, 2, True),
    ("IPsec appliance under --check", IPSEC_UP, {}, None, False, 2, True),
    ("IPsec appliance under --check, a tunnel to a former endpoint", IPSEC_UP, {SAS: sas(("ega-aws-1", OUTSIDE[0]), ("ega-aws-2", "203.0.113.9"))}, CHILD_SAS, False, 2, True),
    ("relay of one appliance without stretches", WG_RELAY_UP, {EVPN: sessions(APPLIANCE, WORKLOAD, WORKLOAD2, empty=[APPLIANCE])}, None, False, 0),
    ("relay FRR stopped", DX_RELAY_UP, {FRR: ""}, NO_FRR),
    ("relay without a handshake", WG_RELAY_UP, {WG: "peer: x"}, NO_HANDSHAKE),
    ("appliance BGP down", WG_RELAY_UP, {BGP: sessions(APPLIANCE, down=[APPLIANCE])}, ONPREM),
    ("second appliance down", DX_RELAY_UP, {EVPN: sessions(APPLIANCE, PEER, down=[PEER])}, ONPREM),
    ("no routes from the appliance", IPSEC_RELAY_UP, {EVPN: sessions(APPLIANCE, empty=[APPLIANCE])}, ONPREM),
    ("second workload down, not strict", DX_RELAY_UP, {BGP: sessions(WORKLOAD, WORKLOAD2, down=[WORKLOAD2])}, None),
    ("second workload down", DX_RELAY_UP, {BGP: sessions(WORKLOAD, WORKLOAD2, down=[WORKLOAD2])}, CLOUD, True),
    ("no routes from the second workload", DX_RELAY_UP, {EVPN: sessions(APPLIANCE, PEER, WORKLOAD, WORKLOAD2, empty=[WORKLOAD2])}, CLOUD, True),
    ("second workload's EVPN session down", DX_RELAY_UP, {EVPN: sessions(APPLIANCE, PEER, WORKLOAD, WORKLOAD2, down=[WORKLOAD2])}, CLOUD, True),
    ("a VXLAN interface on the relay", DX_RELAY_UP, {VXLAN: "9: vxlan10100: <UP>"}, "No VXLAN interfaces"),
    ("WireGuard appliance, strict", WG_UP, {}, None, True),
    ("appliance of a pair, strict", PAIR_UP, {}, None, True),
    ("IPsec appliance", IPSEC_UP, {}, None),
    ("appliance FRR stopped", PAIR_UP, {FRR: ""}, NO_FRR),
    ("appliance without a handshake", WG_UP, {WG: "peer: x"}, NO_HANDSHAKE),
    ("missing VNI", PAIR_UP, {VNI % 10100: {}}, DEAD_VNI),
    ("second VXLAN port down or off its bridge", PAIR_UP, {VNI % 10200: vni(10200, inKernel="False")}, DEAD_VNI),
    ("second stretch's gateway interface down", PAIR_UP, {VNI % 10200: vni(10200, sviInterface="unknown")}, DEAD_VNI),
    ("second stretch's VNI on the first stretch's gateway", PAIR_UP, {VNI % 10200: vni(10200, sviInterface="trunk.100")}, DEAD_VNI),
    ("workload routes not required outside strict mode", PAIR_UP, {VTEPS % n: vteps(workload="-") for n in (10100, 10200)}, None),
    ("a host's entry FRR does not know", PAIR_UP, {FDB % 10100: fdb(HOST, GONE)}, STALE),
    ("a stale entry on the second stretch", PAIR_UP, {FDB % 10200: fdb(GONE)}, STALE),
    ("a stale entry when FRR lists no MAC", PAIR_UP, {FDB % 10100: fdb(GONE), MACS % 10100: {}}, STALE),
    ("a stale entry under --check", PAIR_UP, {FDB % 10100: fdb(HOST, GONE)}, STALE, False, 2, True),
    ("bridge fails", PAIR_UP, {FDB % 10100: "FAIL", MACS % 10100: {}}, STALE),
    ("the Type-4 route of another VTEP", PAIR_UP, {ES: [{"flags": ["local", "operUp"], "vteps": [{"vtep": "192.0.2.3", "dfPreference": 50000}]}]}, SHARED),
    ("only an unrelated VTEP floods", WG_UP, {VTEPS % 10100: "\n".join(["Remote VTEPs for this VNI:", "  192.0.2.3 flood: HER"]), VTEPS % 10200: vteps()}, "remote VTEPs per VNI", True),
    # The polls run once more in this harness (retries: 1), so a fault that clears on the second try must pass.
    ("a relay session that comes up late", PAIR_UP, {BGP: {"then": [sessions(RELAY, RELAY2, down=[RELAY]), sessions(RELAY, RELAY2)]}}, None),
    ("a handshake that comes late", WG_UP, {WG: {"then": ["peer: x", HANDSHAKE[WG]]}}, None, True),
    ("second relay down", PAIR_UP, {BGP: sessions(RELAY, RELAY2, down=[RELAY2])}, SESSION),
    # The peer's routes go with the relays, and the failure must still name the relays.
    ("both relays down", PAIR_UP, {BGP: sessions(RELAY, RELAY2, down=[RELAY, RELAY2]), ES: segment("local", "operUp")}, SESSION),
    ("no local segment", PAIR_UP, {ES: segment("remote", "operUp", dfPreference=1)}, SHARED),
    ("segment down", PAIR_UP, {ES: segment("local", "remote", dfPreference=1)}, SHARED),
    ("no Type-4 route from the peer", PAIR_UP, {ES: segment("local", "remote", "operUp")}, SHARED),
    ("second stretch without the peer appliance's Type-3 route", PAIR_UP, {VTEPS % 10200: vteps(peer="-")}, "remote VTEPs per VNI", True),
    ("second stretch without a workload's Type-3 route", PAIR_UP, {VTEPS % 10200: vteps(workload="-")}, "remote VTEPs per VNI", True),
    ("a tunnel to a former AWS endpoint", IPSEC_UP, {SAS: sas(("ega-aws-1", OUTSIDE[0]), ("ega-aws-2", "203.0.113.9"))}, CHILD_SAS),
    ("second underlay session down", IPSEC_UP, {BGP: sessions(*AWS, down=[AWS[1]])}, UNDERLAY),
    ("second workload VTEP unreachable", IPSEC_UP, {PING % WORKLOAD2: "20 packets transmitted, 0 received, 100% packet loss"}, LOSS),
]


def play(tmp, _name, fabric, fault, want, strict=False, stretches=2, check=False):
    """Run one case; return its output if it did not end as wanted."""
    role, transport, count, healthy = fabric
    groups = {"onprem": [("appliance", APPLIANCE), ("appliance2", PEER)][:count], "cloud_infra": [("relay", RELAY), ("relay2", RELAY2)][:count],
              "cloud_workload": [("workload", WORKLOAD), ("workload2", WORKLOAD2)]}
    asns = {"onprem": 65044, "cloud_infra": 65100, "cloud_workload": 65200}
    inventory = {"all": {
        "vars": {"ansible_connection": "local", "ansible_shell_executable": "/bin/bash", "ansible_python_interpreter": sys.executable, "role": role, "evpn_transport_type": transport,
                 "evpn_health_check_workload": strict, "evpn_aws_vpn_health_check": False, "evpn_bgp_workload_asn": 65200, "evpn_trunk_interface": "trunk0", "evpn_stretches": [
                     {"vlan": v, "name": f"vlan{v}", "subnet": f"10.42.{n}.0/24", "onprem_gateway": f"10.42.{n}.1"} for n, v in ((1, 100), (2, 200))[:stretches]]},
        "children": {**{g: {"hosts": {h: {"evpn_bgp_ip": ip, "evpn_bgp_asn": asns[g] + n, "evpn_wireguard_tunnel_ip": WG_RELAY + "/24"}
                                      for n, (h, ip) in enumerate(hosts)}} for g, hosts in groups.items()},
                     "target": {"hosts": {"relay" if role == "evpn_cloud_infra" else "appliance": {}}}}}}
    case = Path(tempfile.mkdtemp(dir=tmp))
    Path(case, "hosts.json").write_text(json.dumps(inventory))
    Path(case, "answers.json").write_text(json.dumps({**healthy, **fault}))
    result = subprocess.run(["ansible-playbook", *(["--check"] if check else []), "-i", str(case / "hosts.json"), str(HERE / "play.yml")], capture_output=True, text=True, check=False, env=dict(
        os.environ, PATH=f"{tmp}/bin{os.pathsep}{os.environ['PATH']}", ANSIBLE_ROLES_PATH=f"{tmp}/roles", ANSIBLE_NOCOLOR="1",
        # ANSIBLE_HOME moves the default collection path, so name it.
        ANSIBLE_COLLECTIONS_PATH=os.pathsep.join([os.path.expanduser("~/.ansible/collections"), "/usr/share/ansible/collections",
                                                  os.environ.get("ANSIBLE_COLLECTIONS_PATH", "")]),
        ANSIBLE_HOME=str(case), ANSIBLE_REMOTE_TEMP=str(case), ANSWERS=str(case / "answers.json")))
    failed = re.search(r"^TASK \[([^\n]*)\] \**\n(?:(?!TASK \[)[^\n]*\n)*?(?:fatal|failed): ", result.stdout, re.M)
    ok = want in failed[1] if want and failed else result.returncode == 0 and not want
    return "" if ok else result.stdout[-3000:] + result.stderr


def main():
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "bin").mkdir()
        for command in ("podman", "wg", "ip", "bridge", "ipsec", "ping"):
            Path(tmp, "bin", command).symlink_to(Path(__file__).resolve())
        Path(tmp, "ega-aws.conf").write_text("".join(
            f"conn ega-aws-{n}\n  right={outside}\n  leftinterface-ip={aws[:-1]}2/30\n" for n, (outside, aws) in enumerate(zip(OUTSIDE, AWS), 1)))
        # Copy the roles without the polls' waits and with the IPsec configuration here.
        shutil.copytree(HERE.parents[1] / "ansible/roles", Path(tmp, "roles"), copy_function=shutil.copyfile)
        for path in Path(tmp, "roles").glob("*/tasks/health_check*.yml"):
            text = re.sub(r"retries: \d+", "retries: 1", path.read_text())
            path.write_text(re.sub(r"delay: \d+", "delay: 0", text).replace("/etc/ipsec.d/", tmp + "/"))
        with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
            results = list(pool.map(lambda case: play(tmp, *case), CASES))
    for case, output in zip(CASES, results):
        print("FAIL" if output else "ok  ", case[0], output)
    return any(results)


if __name__ == "__main__":
    if os.path.basename(sys.argv[0]) == "run.py":
        sys.exit(main())
    line = " ".join([os.path.basename(sys.argv[0]), *sys.argv[1:]])
    answer = json.loads(Path(os.environ["ANSWERS"]).read_text()).get(line)
    if isinstance(answer, dict) and "then" in answer:
        # A fault that clears: the answers in "then", one per call, the last one for every call after.
        calls = Path(os.environ["ANSWERS"] + ".calls")
        seen = json.loads(calls.read_text()) if calls.exists() else {}
        number = seen.get(line, 0)
        calls.write_text(json.dumps({**seen, line: number + 1}))
        answer = answer["then"][min(number, len(answer["then"]) - 1)]
    if answer is None:
        sys.exit("unexpected command: " + line)
    if answer == "FAIL":
        sys.exit(1)
    print(answer if isinstance(answer, str) else json.dumps(answer, indent=2 if isinstance(answer, dict) else None))
