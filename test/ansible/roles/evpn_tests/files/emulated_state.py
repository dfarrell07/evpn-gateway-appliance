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
    return any(path.get("valid") is True and not path.get("stale") and not path.get("removed")
               and any(hop["ip"] == vtep for hop in path["nexthops"])
               for path in route["paths"])


def check_session(neighbors, rib, fdb, state, route_state, peer, local, remote, side, stretches,
                  workload_gateway_ips):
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
            # The table can be empty while the kernel still forwards to the far VTEP.
            left = [row for row in fdb if row["ifname"] == f"vxlan{vni}" and row.get("dst") == remote]
            if left:
                raise ValueError(f"vxlan{vni}: FDB rows to {remote} remain after shutdown: {left}")
            continue
        imet = f"[3]:[0]:[32]:[{remote}]"
        # The far side's gateway: the on-prem one behind the appliance, or the workload one behind the VTEP.
        gateway = stretch["onprem_gateway"] if side == "onprem" else workload_gateway_ips[stretch["name"]]
        if imet not in routes or not learned(routes[imet], remote):
            raise ValueError(f"{rd}: missing IMET via {remote}")
        if not any(prefix.startswith("[2]:[0]:[48]:") and prefix.endswith(f":[32]:[{gateway}]")
                   and learned(route, remote) for prefix, route in routes.items()):
            raise ValueError(f"{rd}: missing gateway Type-2 for {gateway} via {remote}")


def check_host(rib, fdb, neighbors, state, vtep, vni, mac, ip):
    rd = f"{vtep}:{vni}"
    routes = rib.get(rd, {})
    imet = f"[3]:[0]:[32]:[{vtep}]"
    port = f"vxlan{vni}"
    rows = [row for row in fdb if row["ifname"] == port]
    to_vtep = [row for row in rows if "self" in row["flags"] and row.get("dst") == vtep]
    if imet not in routes or not learned(routes[imet], vtep) or not any(row["mac"] == "00:00:00:00:00:00" for row in to_vtep):
        raise ValueError(f"{rd}: missing IMET or {port} flood entry to {vtep}")

    mac_prefix = f"[2]:[0]:[48]:[{mac}]"
    # Any Type-2 still naming the IP counts too: it may now be advertised with another MAC.
    host_routes = [prefix for prefix in routes
                   if prefix.startswith(mac_prefix) or prefix.startswith("[2]:") and prefix.endswith(f":[32]:[{ip}]")]
    host_rows = [row for row in rows if row["mac"] == mac]
    # Zebra programs the remote host's binding into the kernel as an externally learned neighbor on the SVI.
    # `ip -j neigh` reports extern_learn as a top-level key (null when set), unlike the flags list of `bridge -j fdb`.
    host_neighbors = [row for row in neighbors if row.get("dst") == ip
                      and ("extern_learn" in row or "extern_learn" in row.get("flags", []))]
    if state == "absent":
        if host_routes or host_rows or host_neighbors:
            raise ValueError(f"{rd}: {mac} still has routes {host_routes}, FDB rows {host_rows} "
                             f"or kernel neighbors {host_neighbors}")
    elif state == "present":
        binding = f"{mac_prefix}:[32]:[{ip}]"
        if binding not in routes or not learned(routes[binding], vtep):
            raise ValueError(f"{rd}: missing Type-2 for {mac}/{ip} via {vtep}")
        vxlan_entry = any(row["mac"] == mac and "extern_learn" in row["flags"] for row in to_vtep)
        bridge_entry = any(row.get("master") == f"br-vni{vni}" and row.get("vlan", 0) == 0
                           and "extern_learn" in row["flags"] for row in host_rows)
        if not vxlan_entry or not bridge_entry:
            raise ValueError(f"{port}: missing bridge or VXLAN entry for {mac} via {vtep}: {host_rows}")
        if not any(row.get("lladdr") == mac for row in host_neighbors):
            raise ValueError(f"br-vni{vni}: missing kernel neighbor {ip} at {mac}: {neighbors}")
    else:
        raise ValueError(f"unknown host state: {state}")


if __name__ == "__main__":
    try:
        mode, *args = sys.argv[1:]
        if mode == "session":
            state, route_state, peer, local, remote, side, stretches, workload_gateway_ips = args
            check_session(vtysh(f"show bgp neighbors {peer} json"), vtysh("show bgp l2vpn evpn json"),
                          read_json("bridge", "-j", "fdb", "show"),
                          state, route_state, peer, local, remote, side, json.loads(stretches),
                          json.loads(workload_gateway_ips))
        elif mode == "host":
            state, vtep, vni, mac, ip = args
            check_host(vtysh("show bgp l2vpn evpn json"), read_json("bridge", "-j", "fdb", "show"),
                       read_json("ip", "-j", "neigh", "show", "dev", f"br-vni{vni}"), state, vtep, int(vni), mac, ip)
        else:
            sys.exit(f"unknown probe: {mode}")
    except (KeyError, IndexError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"emulated EVPN check {' '.join(sys.argv[1:])} failed: {exc}")
