#!/usr/bin/env python3
"""Check live state on a standalone VTEP in the emulated fabric."""

import json
import os
import subprocess
import sys


def read_json(*command):
    return json.loads(subprocess.check_output(command, timeout=30))


def vtysh(command):
    return read_json("podman", "exec", "frr", "vtysh", "-c", command)


def learned(route, vtep):
    # "show bgp l2vpn evpn json" lists paths directly under each NLRI.
    return any(path.get("valid") is True and not path.get("stale")
               and any(hop["ip"] == vtep for hop in path["nexthops"])
               for path in route["paths"])


def check_session(neighbors, rib, state, route_state, peer, local, remote, gateway_key, stretches):
    neighbor = neighbors[peer]
    observed = neighbor["bgpState"]
    if state == "up":
        if observed != "Established":
            raise ValueError(f"{peer}: state {observed}")
        families = neighbor["neighborCapabilities"]["multiprotocolExtensions"]
        for family in ("ipv4Unicast", "l2VpnEvpn"):
            if families.get(family, {}).get("advertisedAndReceived") is not True:
                raise ValueError(f"{peer}: {family} not negotiated: {families}")
    elif state != "down" or observed not in ("Idle", "Connect", "Active", "Clearing"):
        raise ValueError(f"{peer}: expected {state}, observed {observed}")

    for stretch in stretches:
        vni = 10000 + stretch["vlan"]
        # Even during the fault, the local IMET must be visible in the same query.
        if f"[3]:[0]:[32]:[{local}]" not in rib.get(f"{local}:{vni}", {}):
            raise ValueError(f"missing local IMET for {local}:{vni}")
        rd = f"{remote}:{vni}"
        routes = rib.get(rd, {})
        if route_state == "down":
            if any(prefix.startswith("[") for prefix in routes):
                raise ValueError(f"{rd}: routes still present after shutdown: {list(routes)}")
            continue
        imet = f"[3]:[0]:[32]:[{remote}]"
        gateway = stretch[gateway_key]
        if imet not in routes or not learned(routes[imet], remote):
            raise ValueError(f"{rd}: missing IMET via {remote}")
        if not any(prefix.startswith("[2]:[0]:[48]:") and prefix.endswith(f":[32]:[{gateway}]")
                   and learned(route, remote) for prefix, route in routes.items()):
            raise ValueError(f"{rd}: missing gateway Type-2 for {gateway} via {remote}")


def check_host(rib, fdb, state, vtep, vni, mac, ip):
    rd = f"{vtep}:{vni}"
    routes = rib.get(rd, {})
    imet = f"[3]:[0]:[32]:[{vtep}]"
    port = f"vxlan{vni}"
    rows = [row for row in fdb if row["ifname"] == port]
    to_vtep = [row for row in rows if "self" in row["flags"] and row.get("dst") == vtep]
    if imet not in routes or not learned(routes[imet], vtep) or not any(row["mac"] == "00:00:00:00:00:00" for row in to_vtep):
        raise ValueError(f"{rd}: missing IMET or {port} flood entry to {vtep}")

    mac_prefix = f"[2]:[0]:[48]:[{mac}]"
    host_routes = [prefix for prefix in routes if prefix.startswith(mac_prefix)]
    host_rows = [row for row in rows if row["mac"] == mac]
    if state == "absent":
        if host_routes or host_rows:
            raise ValueError(f"{rd}: {mac} still has routes {host_routes} or FDB rows {host_rows}")
    elif state == "present":
        binding = f"{mac_prefix}:[32]:[{ip}]"
        if binding not in routes or not learned(routes[binding], vtep):
            raise ValueError(f"{rd}: missing Type-2 for {mac}/{ip} via {vtep}")
        vxlan_entry = any(row["mac"] == mac and "extern_learn" in row["flags"] for row in to_vtep)
        bridge_entry = any(row.get("master") == f"br-vni{vni}" and row.get("vlan", 0) == 0
                           and "extern_learn" in row["flags"] for row in host_rows)
        if not vxlan_entry or not bridge_entry:
            raise ValueError(f"{port}: missing bridge or VXLAN entry for {mac} via {vtep}: {host_rows}")
    else:
        raise ValueError(f"unknown host state: {state}")


def window_note(elapsed):
    # A count older than FRR's 180-second window starts again, which reads like a missed move.
    if elapsed <= 180:
        return ""
    return f"; the lab may be too slow: {elapsed} s since move 1, over FRR's 180 s duplicate-address window"


def check_move(move, vni, mac, ip, location, previous, elapsed):
    row = vtysh(f"show evpn mac vni {vni} mac {mac} json")[mac]
    neighbor = vtysh(f"show evpn arp-cache vni {vni} ip {ip} json")
    sequence = row["remoteSequence"]
    if (row["type"] != "remote" or row["remoteVtep"] != location
            or type(sequence) is not int or sequence <= previous):
        raise ValueError(f"move {move}: expected {mac} via {location} with sequence > {previous}, got {row}")
    if (neighbor["ip"] != ip or neighbor["mac"] != mac or neighbor["type"] != "remote"
            or neighbor["state"] != "active" or neighbor["remoteVtep"] != location or neighbor["remoteSequence"] != sequence):
        raise ValueError(f"move {move}: expected {mac}/{ip} installed via {location} at sequence {sequence}, got {neighbor}")
    # The workload starts counting on its first remote-to-local learn, then
    # counts both directions. It is the remote observer on even moves.
    if move and move % 2 == 0 and (row["detectionCount"] != move or row["isDuplicate"] is not False):
        raise ValueError(f"move {move}: unexpected pre-threshold DAD state for {mac}: {row}{window_note(elapsed)}")
    print(sequence)


def check_duplicate(vni, mac, elapsed):
    duplicates = vtysh(f"show evpn mac vni {vni} duplicate json")
    row = duplicates.get("macs", {}).get(mac, {})
    if row.get("type") != "local" or row.get("detectionCount") != 5 or row.get("isDuplicate") is not True:
        raise ValueError(f"expected {mac} flagged locally on fifth move, got {duplicates}{window_note(elapsed)}")
    print(mac)


def check_forwarding(svi, old_port, vxlan, mac, ip):
    for port in (old_port, vxlan):
        if "LOWER_UP" not in read_json("ip", "-j", "link", "show", "dev", port)[0]["flags"]:
            raise ValueError(f"{port} has no carrier during forwarding probe")

    # Count the peer's echo on VXLAN and all unicast to this MAC on the old
    # port. The Ethernet match also covers the appliance's tagged trunk.
    table = f"ega_move_{os.getpid()}"
    match = f"ip daddr {ip} icmp type echo-request counter"
    rules = f"""create table netdev {table}
add chain netdev {table} old {{ type filter hook egress device "{old_port}" priority 0; }}
add chain netdev {table} move_vxlan {{ type filter hook egress device "{vxlan}" priority 0; }}
add rule netdev {table} old ether daddr {mac} counter
add rule netdev {table} move_vxlan ether daddr {mac} {match}
"""
    subprocess.run(["nft", "-f", "-"], input=rules, text=True, check=True, timeout=5)
    try:
        # Several requests: "ping -c 1" exits on the first reply, before a duplicate of it can be counted.
        ping = subprocess.check_output(["ping", "-n", "-I", svi, "-c", "3", "-i", "0.2", "-W", "2", ip], timeout=5)
        entries = read_json("nft", "-j", "list", "table", "netdev", table)["nftables"]
        counters = {rule["chain"]: rule["expr"][-1]["counter"]["packets"]
                    for entry in entries if (rule := entry.get("rule"))}
        if b"received, 0% packet loss" not in ping or counters.get("old") != 0 or counters.get("move_vxlan") != 3:
            raise ValueError(f"expected three echoes on {vxlan}, none on {old_port}, and one reply to each from {ip}: "
                             f"{counters}, {ping!r}")
    finally:
        subprocess.run(["nft", "delete", "table", "netdev", table], check=True, timeout=5)
    print(ip)


def clear_duplicate(vni, mac):
    command = f"show evpn mac vni {vni} mac {mac} json"
    duplicate = vtysh(command)[mac]["isDuplicate"]
    if duplicate is True:
        subprocess.run(["podman", "exec", "frr", "vtysh", "-c", f"clear evpn dup-addr vni {vni} mac {mac}"],
                       check=True, timeout=30)
    if vtysh(command)[mac]["isDuplicate"] is not False:
        raise ValueError(f"{mac} is still duplicate in VNI {vni}")
    print(f"cleared {mac}" if duplicate else f"clean {mac}")


if __name__ == "__main__":
    try:
        mode, state, *args = sys.argv[1:]
        if mode in ("session", "host"):
            rib = vtysh("show bgp l2vpn evpn json")
        if mode == "session":
            route_state, peer, local, remote, gateway_key, stretches = args
            check_session(vtysh(f"show bgp neighbors {peer} json"), rib,
                          state, route_state, peer, local, remote, gateway_key, json.loads(stretches))
        elif mode == "host":
            vtep, vni, mac, ip = args
            check_host(rib, read_json("bridge", "-j", "fdb", "show"), state, vtep, int(vni), mac, ip)
        elif mode == "move":
            vni, mac, ip, location, previous, elapsed = args
            check_move(int(state), vni, mac, ip, location, int(previous), int(elapsed))
        elif mode == "duplicate":
            mac, elapsed = args
            check_duplicate(state, mac, int(elapsed))
        elif mode == "forward":
            check_forwarding(state, *args)
        elif mode == "clear":
            clear_duplicate(state, *args)
        else:
            sys.exit(f"unknown probe: {mode}")
    except (KeyError, IndexError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"emulated EVPN check {' '.join(sys.argv[1:])} failed: {exc}")
