#!/usr/bin/env python3
"""Check live state on a standalone VTEP in the emulated fabric."""

import json
import subprocess
import sys


def read_json(*command):
    return json.loads(subprocess.check_output(command, timeout=5))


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


if __name__ == "__main__":
    try:
        _, mode, state, route_state, peer, local, remote, gateway_key, stretches = sys.argv
        if mode != "session":
            sys.exit(f"unknown probe: {mode}")
        check_session(vtysh(f"show bgp neighbors {peer} json"), vtysh("show bgp l2vpn evpn json"),
                      state, route_state, peer, local, remote, gateway_key, json.loads(stretches))
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"emulated EVPN check failed: {exc}")
