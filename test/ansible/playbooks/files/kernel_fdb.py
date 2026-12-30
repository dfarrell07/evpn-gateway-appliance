#!/usr/bin/env python3
"""Print the VTEPs a VXLAN FDB entry for a remote MAC makes the kernel forward through, one per line.

Zebra can show the right Ethernet Segment next hops while the kernel forwards through a stale group,
a per-MAC VTEP list, or floods because it rejected the entry. This reads what the kernel installed.

Usage: kernel_fdb.py MAC VNI [PROBE_IP|--shared]

Two layouts are read. A VTEP with one VXLAN device per VNI (`vxlan<VNI>` under `br-vni<VNI>`) is looked up
by name; PROBE_IP then makes the script ping it from the bridge first, to stimulate learning, and require the
neighbour entry. A VTEP with one VXLAN device for every VNI is found through its VLAN-to-VNI tunnel mapping.
Run it through `python3 -c` where the file cannot be copied, as in a pod.
"""

import json
import sys
from subprocess import DEVNULL, CalledProcessError, check_output, run


def read_json(*command):
    return json.loads(check_output(command))


def vxlan_port(vni):
    """Return (device, VLAN or None) of the VXLAN port that carries the VNI."""
    try:
        ports = read_json("bridge", "-j", "vlan", "tunnelshow")
    except (CalledProcessError, ValueError):
        ports = []
    found = [(port["ifname"], tunnel["vlan"] + vni - tunnel["tunid"])
             for port in ports for tunnel in port["tunnels"]
             if tunnel["tunid"] <= vni <= tunnel.get("tunidEnd", tunnel["tunid"])]
    if len(found) > 1:
        sys.exit(f"VNI {vni} is mapped on several VXLAN ports: {found}")
    return found[0] if found else (f"vxlan{vni}", None)


def next_hops(mac, vni, probe_ip=None):
    dev, vlan = vxlan_port(vni)
    bridge = f"br-vni{vni}"
    if probe_ip == "--shared":
        if vlan is None:
            sys.exit(f"Missing VLAN tunnel mapping for VNI {vni}")
        probe_ip = None
    if probe_ip:
        # Stimulate learning on each retry, even if this probe loses its reply.
        run(["ping", "-c", "1", "-W", "1", "-I", bridge, probe_ip], stdout=DEVNULL, check=False)
    rows = [row for row in read_json("bridge", "-j", "fdb", "show", "brport", dev) if row.get("mac") == mac]
    forwarding = [row for row in rows if row.get("master") and
                  (row["master"] == bridge if vlan is None else row.get("vlan") == vlan)]
    if vlan is not None and any("extern_learn" not in row.get("flags", []) for row in forwarding):
        sys.exit(f"Kernel-learned bridge FDB entry for {mac} on {dev} VLAN {vlan}: {forwarding}")
    if not any(row.get("state") != "permanent" for row in forwarding):
        sys.exit(f"No forwarding bridge FDB entry for {mac} on {dev}"
                 f"{'' if vlan is None else f' VLAN {vlan}'}, found {rows}")
    if probe_ip:
        neigh = read_json("ip", "-j", "neigh", "show", "to", probe_ip, "dev", bridge)
        if not any(n.get("lladdr") == mac for n in neigh):
            sys.exit(f"Expected neighbour {probe_ip} at {mac} on {bridge}, found {neigh}")
    entries = [row for row in rows if row.get("src_vni", vni if vlan is None else None) == vni and "self" in row["flags"]]
    if len(entries) != 1:
        sys.exit(f"{len(entries)} VXLAN FDB entries on {dev} for {mac} VNI {vni}: {entries}; kernels without "
                 "upstream fix 7308ef8b4a67 reject FRR next-hop group entries")
    entry, = entries
    # Only EVPN installs remote entries as externally learned; a data-plane one does not count.
    if "extern_learn" not in entry["flags"]:
        sys.exit(f"VXLAN FDB entry on {dev} for {mac} was not installed by EVPN: {entry}")
    if "nhid" not in entry:
        return [entry["dst"]]
    if "dst" in entry:
        sys.exit(f"VXLAN FDB entry has both dst and nhid: {entry}")
    hops = {hop["id"]: hop for hop in read_json("ip", "-j", "nexthop", "show", "fdb")}
    if entry["nhid"] not in hops:
        sys.exit(f"FDB next hop {entry['nhid']} for {mac} is not installed")
    return [hops[member["id"]]["gateway"] for member in hops[entry["nhid"]].get("group", [{"id": entry["nhid"]}])]


if __name__ == "__main__":
    mac, vni, *probe = sys.argv[1:]
    print("\n".join(next_hops(mac, int(vni), *probe)))
