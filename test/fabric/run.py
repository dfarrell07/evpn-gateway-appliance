#!/usr/bin/env python3
"""Render every lab inventory and check across its nodes what failover relies on: both ends of each BGP session agree,
and VTEPs import each other's routes under distinct addresses. Contacts no host."""

from concurrent.futures import ThreadPoolExecutor
from ipaddress import ip_address, ip_interface
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[2]
INVENTORIES = {path.parent.name: (path, {}) for path in sorted(ROOT.glob("test/e2e/inventory/*/hosts.yml"))}
# No lab has one appliance with two relays, or relays with different ASNs.
INVENTORIES["relay pair"] = (ROOT / "ansible/extensions/molecule/deploy/validation/relay_inventory.yml",
                             {"_relay_b_bgp_asn": 65101})


def parse(frr):
    """Map each FRR context, as the tuple of its enclosing headers, to its commands."""
    contexts, path = {}, []
    for line in frr.splitlines():
        command = line.strip()
        if command and not command.startswith("!"):
            del path[len(line) - len(line.lstrip()):]
            contexts.setdefault(tuple(path), []).append(command)
            path.append(command)
    return contexts


class Node:
    """One host's _node variables from render.yml. A discovered workload speaker has no configuration (frr is None)."""

    def __init__(self, path):
        self.name = path.stem
        self.__dict__.update(json.loads(path.read_text()))
        self.addresses = {self.address, self.tunnel_address.split("/")[0]} - {""}
        self.rendered = self.frr is not None
        self.frr = parse(self.frr or "")
        self.router = f"router bgp {self.asn}"
        # Peer address -> {"session" or an address family: its options}.
        self.sessions = {}
        for context, commands in self.frr.items():
            for _, peer, option in (c.split(" ", 2) for c in commands if c.startswith("neighbor ")):
                family = context[1].removeprefix("address-family ") if len(context) > 1 else "session"
                self.sessions.setdefault(peer, {}).setdefault(family, []).append(option)

    def commands(self, *context):
        return self.frr.get(context, [])


def by_group(nodes, group):
    return [node for node in nodes if node.group == group]


def check_sessions(nodes):
    """Each appliance and each workload peers with each relay, with the same settings at both ends."""
    appliances, relays, workloads = (by_group(nodes, g) for g in ("onprem", "cloud_infra", "cloud_workload"))
    pairs = [(a, r, len(appliances) == 2 or len(relays) == 2) for a in appliances for r in relays]
    pairs += [(w, r, len(relays) == 2) for w in workloads for r in relays]
    if not pairs:
        yield "no sessions to check"
    for first, second, bfd in pairs:
        settings = {}
        for near, far in ((first, second), (second, first)):
            if not near.rendered:
                continue
            end = f"{near.name} to {far.name}"
            peers = near.sessions.keys() & far.addresses
            if len(peers) != 1:
                yield f"{end}: {len(peers)} sessions"
                continue
            peer = peers.pop()
            session = near.sessions[peer]
            options = session.get("session", [])
            multihop = [o for o in options if o.startswith("ebgp-multihop")]
            if not multihop and ip_address(peer) not in ip_interface(near.tunnel_address or near.address).network:
                yield f"{end}: {peer} is not on a connected network and has no ebgp-multihop"
            if f"remote-as {far.asn}" not in options:
                yield f"{end}: remote-as is not {far.asn}"
            if any(o.split()[0] == "bfd" for o in options) != bfd:
                yield f"{end}: BFD is {'off' if bfd else 'on'}"
            if bfd and not any(re.fullmatch(r"timers [1-9]\d* [1-9]\d*", o) for o in options):
                yield f"{end}: no timers, so some FRR releases keep the session 30 s after BFD loses the peer"
            if near in appliances and multihop and f"update-source {near.address}" not in options:
                yield f"{end}: does not source from {near.address}, the relay's neighbor"
            if near in relays and "attribute-unchanged next-hop" not in session.get("l2vpn evpn", []):
                yield f"{end}: the relay replaces the VTEP next hop"
            families = sorted(family for family, commands in session.items() if "activate" in commands)
            if "l2vpn evpn" not in families:
                yield f"{end}: EVPN is not activated"
            # Single-hop and multihop BFD use different ports, so multihop has to match too.
            settings[end] = str([bool(multihop), families])
        if len(set(settings.values())) > 1:
            yield f"the ends differ: {settings}"


def check_vteps(nodes):
    """Each VTEP identifies its routes and sends VXLAN with its own address, and imports every VTEP's route target."""
    vteps = by_group(nodes, "onprem") + by_group(nodes, "cloud_workload")
    for node in (n for n in nodes if n.rendered):
        if f"bgp router-id {node.address}" not in node.commands(node.router):
            yield f"{node.name}: the router ID is not {node.address}"
        for vni in (10000 + vlan for vlan in node.vlans if node in vteps):
            commands = node.commands(node.router, "address-family l2vpn evpn", f"vni {vni}")
            if f"rd {node.address}:{vni}" not in commands:
                yield f"{node.name}: the VNI {vni} RD is not {node.address}:{vni}"
            for kind, asns in (("import", {v.asn for v in vteps}), ("export", {node.asn})):
                targets = sorted(c.split()[-1] for c in commands if c.startswith(f"route-target {kind} "))
                if targets != sorted(f"{asn}:{vni}" for asn in asns):
                    yield f"{node.name}: VNI {vni} {kind}s {targets}"
        for interface in yaml.safe_load(node.nmstate)["interfaces"] if node.nmstate else []:
            if interface.get("vxlan", {}).get("local", node.address) != node.address:
                yield f"{node.name}: {interface['name']} does not send from {node.address}"


def render(name, tmp):
    """The inventory's rendered nodes, or ansible-playbook's output when it fails."""
    inventory, extra = INVENTORIES[name]
    out = Path(tmp, name)
    out.mkdir()
    result = subprocess.run(["ansible-playbook", "-i", str(inventory), str(ROOT / "test/fabric/render.yml"), "-e",
                             json.dumps({"out": str(out), "ansible_python_interpreter": sys.executable,
                                         "ansible_remote_tmp": tmp, **extra})],
                            env=dict(os.environ, ANSIBLE_ROLES_PATH=str(ROOT / "ansible/roles")),
                            capture_output=True, text=True)
    if result.returncode:
        return (result.stdout + result.stderr)[-4000:]
    return [Node(path) for path in sorted(out.iterdir())]


def main():
    failed = 0
    with tempfile.TemporaryDirectory(prefix="ega-fabric-") as tmp, ThreadPoolExecutor(3) as pool:
        for name, nodes in zip(INVENTORIES, pool.map(lambda name: render(name, tmp), INVENTORIES)):
            problems = [nodes] if isinstance(nodes, str) else [
                f"{check.__name__}: {problem}" for check in (check_sessions, check_vteps)
                for problem in check(nodes)]
            print("\n     ".join([("FAIL " if problems else "ok   ") + name, *problems]))
            failed += bool(problems)
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
