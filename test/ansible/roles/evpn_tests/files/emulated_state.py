#!/usr/bin/env python3
"""Check live state on a standalone VTEP in the emulated fabric."""

import json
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


if __name__ == "__main__":
    try:
        mode, state, *args = sys.argv[1:]
        rib = vtysh("show bgp l2vpn evpn json")
        if mode == "session":
            route_state, peer, local, remote, gateway_key, stretches = args
            check_session(vtysh(f"show bgp neighbors {peer} json"), rib,
                          state, route_state, peer, local, remote, gateway_key, json.loads(stretches))
        elif mode == "host":
            vtep, vni, mac, ip = args
            check_host(rib, read_json("bridge", "-j", "fdb", "show"), state, vtep, int(vni), mac, ip)
        else:
            sys.exit(f"unknown probe: {mode}")
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"emulated EVPN check failed: {exc}")
