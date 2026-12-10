#!/usr/bin/env python3
"""Compare the lab's EVPN routes with the VXLAN devices and gateway SVIs that originate them."""

import json
import subprocess
import sys
from ipaddress import IPv4Address


def read_json(*command):
    output = subprocess.check_output(command, text=True)
    try:
        return json.loads(output)
    except ValueError as exc:
        raise ValueError(f"{' '.join(command)} returned invalid JSON: {output[:160]!r}") from exc


def local_origins(stretches, side, vtep, asn):
    if not stretches:
        raise ValueError("no stretches to check")
    links = {link["ifname"]: link for link in read_json("ip", "-d", "-j", "address", "show")}
    origins = []
    for stretch in stretches:
        vlan = stretch["vlan"]
        vni = 10000 + vlan
        vxlan = links[f"vxlan{vni}"]["linkinfo"]["info_data"]
        svi = links[f"trunk.{vlan}" if side == "onprem" else f"br-vni{vni}"]
        gateway = stretch[f"{side}_gateway"]
        if vxlan["id"] != vni or vxlan["local"] != vtep:
            raise ValueError(f"VNI {vni}: expected VXLAN source {vtep}, got {vxlan}")
        if gateway not in {addr["local"] for addr in svi["addr_info"] if addr["family"] == "inet"}:
            raise ValueError(f"{svi['ifname']} lacks gateway {gateway}")
        origins.append(dict(vni=vni, vtep=vxlan["local"], asn=asn, mac=svi["address"], ip=gateway))
    return origins


def vtysh(command):
    return read_json("podman", "exec", "frr", "vtysh", "-c", command)


def valid_paths(route):
    return (path for paths in route["paths"] for path in paths if path.get("valid") is True and not path.get("stale"))


def route_targets(path):
    return {rt for rt in path["extendedCommunity"]["string"].split() if rt.startswith("RT:")}


def check_edge(vtep, mac, esi, asn):
    rd = f"{vtep}:10100"
    route = vtysh(f"show bgp l2vpn evpn route rd {rd} mac {mac} json")
    if route.get("rd") == rd and route.get("routeType") == 2 and route.get("mac") == mac:
        for path in valid_paths(route):
            if (path.get("esi") == esi and str(path.get("vni")) == "10100"
                    and route_targets(path) == {f"RT:{asn}:10100"}
                    and {nh["ip"] for nh in path["nexthops"]} == {vtep}):
                return
    raise ValueError(f"{rd}: missing Type-2 for {mac} on ES {esi} via {vtep} with RT:{asn}:10100")


def check_routes(origins, kind_vteps, workload_asn, local_vtep, relay_asn):
    targets = {}
    origin_asns = {o["vtep"]: o["asn"] for o in origins}
    bindings = {(o["vni"], o["vtep"], o["mac"], o["ip"]) for o in origins}
    gateway_ips = {o["ip"] for o in origins}
    gateway_macs = {o["mac"] for o in origins}
    # FRR rejects a received Type-2 for a local SVI MAC. The relay and workload
    # still have to see both advertisements for a multihomed anycast gateway.
    local_macs = {o["mac"] for o in origins if o["vtep"] == local_vtep}
    required = {b for b in bindings if b[1] == local_vtep or b[2] not in local_macs}
    for origin in origins:
        vni, vtep = origin["vni"], origin["vtep"]
        key = (vni, vtep)
        if key in targets:
            raise ValueError(f"duplicate VXLAN source {vtep} for VNI {vni}")
        targets[key] = f"RT:{origin['asn']}:{vni}"
    if not targets:
        raise ValueError("no managed VTEPs to check")
    vnis = {vni for vni, _ in targets}
    for annotation in kind_vteps:
        vtep, = json.loads(annotation)["ega-vtep"]["ips"]
        vtep = str(IPv4Address(vtep))
        origin_asns[vtep] = workload_asn
        for vni in vnis:
            key = (vni, vtep)
            if key in targets:
                raise ValueError(f"duplicate kind VTEP {vtep} for VNI {vni}")
            targets[key] = f"RT:{workload_asn}:{vni}"

    table = vtysh("show bgp l2vpn evpn route detail json")
    imets = set()
    learned = set()
    for rd, routes in table.items():
        if not isinstance(routes, dict):
            continue
        origin = rd.split(":")[0]
        for prefix, route in routes.items():
            if not prefix.startswith("["):
                continue
            if origin not in origin_asns:
                raise ValueError(f"{rd} {prefix}: unexpected RD origin")
            # Each managed VTEP peers only with the relay. The relay itself learns routes directly.
            if local_vtep and origin != local_vtep:
                path = next(valid_paths(route), None)
                if path is None or sum(len(group) for group in route["paths"]) != 1:
                    raise ValueError(f"{rd} {prefix}: expected one valid, non-stale path from the relay")
                hops = [nh["ip"] for nh in path["nexthops"]]
                as_path = path["aspath"]["string"]
                expected = f"{relay_asn} {origin_asns[origin]}"
                if hops != [origin] or as_path != expected:
                    raise ValueError(f"{rd} {prefix}: next hops {hops}, AS path {as_path!r}, "
                                     f"expected [{origin}] and {expected!r}")
            if not prefix.startswith(("[2]:", "[3]:")):
                continue
            for path in valid_paths(route):
                imet = route["routeType"] == 3
                vni = int(path["pmsi"]["label"] if imet else path["vni"])
                vtep, = [nh["ip"] for nh in path["nexthops"]]
                key = (vni, vtep)
                rts = route_targets(path)
                if key not in targets or rts != {targets[key]}:
                    raise ValueError(f"{prefix} via {vtep} VNI {vni}: got {sorted(rts)}, expected {targets.get(key)}")
                if imet:
                    if route["ip"] != vtep:
                        raise ValueError(f"{prefix}: originator differs from next hop {vtep}")
                    imets.add(key)
                # Learned hosts may add Type-2s. The gateway bindings are fixed by the SVIs.
                elif route.get("ipLen") == 32 and (route["ip"] in gateway_ips or route["mac"] in gateway_macs):
                    learned.add((vni, vtep, route["mac"], route["ip"]))
    if imets != targets.keys() or required - learned or learned - bindings:
        raise ValueError(f"missing Type-3 {sorted(targets.keys() - imets)}, missing Type-2 {sorted(required - learned)}, "
                         f"unexpected gateway MAC/IP {sorted(learned - bindings)}")

    if local_vtep:
        for vni in vnis:
            expected = {ip for v, ip in targets if v == vni and ip != local_vtep}
            state = vtysh(f"show evpn vni {vni} json")
            remote = {peer["ip"] for peer in state["remoteVteps"]}
            if remote != expected:
                raise ValueError(f"VNI {vni}: installed remote VTEPs {sorted(remote)}, expected {sorted(expected)}")


if __name__ == "__main__":
    try:
        if sys.argv[1] == "local":
            print(json.dumps(local_origins(json.loads(sys.argv[2]), *sys.argv[3:])))
        elif sys.argv[1] == "edge":
            check_edge(*sys.argv[2:])
        elif sys.argv[1] == "check":
            check_routes(json.loads(sys.argv[2]), json.loads(sys.argv[3]), *sys.argv[4:])
        else:
            sys.exit("expected local, check or edge")
    except (AttributeError, KeyError, TypeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"EVPN route check failed: {exc}")
