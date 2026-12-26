#!/usr/bin/env python3
"""Compare the lab's EVPN routes with the VXLAN devices and gateway SVIs that originate them."""

import json
import re
import subprocess
import sys
from ipaddress import IPv4Address


def read_json(*command):
    output = subprocess.check_output(command, text=True)
    try:
        return json.loads(output)
    except ValueError as exc:
        raise ValueError(f"{' '.join(command)} returned invalid JSON: {output[:160]!r}") from exc


def vxlan_without_learning(links, vni):
    info = links.get(f"vxlan{vni}", {}).get("linkinfo", {})
    vxlan = info.get("info_data", {})
    port = info.get("info_slave_data", {})
    if (info.get("info_kind") != "vxlan" or info.get("info_slave_kind") != "bridge"
            or vxlan.get("learning") is not False or port.get("learning") is not False):
        raise ValueError(f"vxlan{vni}: expected learning off on VXLAN and bridge port, got {info}")
    return vxlan


def local_origins(stretches, side, vtep, asn, workload_gateways="{}"):
    # The inventory declares only the on-prem gateway of a stretch; the standalone workload VTEP's is simulator
    # input (evpn_test_workload_gateway_ips, by stretch name).
    workload_gateways = json.loads(workload_gateways)
    if not stretches:
        raise ValueError("no stretches to check")
    links = {link["ifname"]: link for link in read_json("ip", "-d", "-j", "address", "show")}
    origins = []
    for stretch in stretches:
        vlan = stretch["vlan"]
        vni = 10000 + vlan
        vxlan = vxlan_without_learning(links, vni)
        svi = links[f"trunk.{vlan}" if side == "onprem" else f"br-vni{vni}"]
        gateway = stretch["onprem_gateway"] if side == "onprem" else workload_gateways[stretch["name"]]
        if vxlan["id"] != vni or vxlan["local"] != vtep:
            raise ValueError(f"VNI {vni}: expected VXLAN source {vtep}, got {vxlan}")
        if gateway not in {addr["local"] for addr in svi["addr_info"] if addr["family"] == "inet"}:
            raise ValueError(f"{svi['ifname']} lacks gateway {gateway}")
        origins.append(dict(vni=vni, vtep=vxlan["local"], asn=asn, mac=svi["address"], ip=gateway))
    return origins


def vtysh(command):
    return read_json("podman", "exec", "frr", "vtysh", "-c", command)


def check_anycast(vlans):
    mac = "02:00:5e:00:00:01"
    if not vlans:
        raise ValueError("no stretches to check for the anycast gateway MAC")
    links = {link["ifname"]: link for link in read_json("ip", "-d", "-j", "link", "show")}
    for vlan in vlans:
        vni = 10000 + int(vlan)
        # A link event can reapply the bridge port, so look again after every fault.
        vxlan_without_learning(links, vni)
        svi = f"trunk.{vlan}"
        detail = vtysh(f"show evpn mac vni {vni} mac {mac} json")
        entry = detail.get(mac) if isinstance(detail, dict) else None
        if (not isinstance(entry, dict) or entry.get("type") != "local" or entry.get("intf") != svi
                or entry.get("isDuplicate") is not False):
            raise ValueError(f"VNI {vni}: expected a local, non-duplicate gateway {mac} on {svi}, got {detail}")
        # Zebra initializes both sequences to zero on these freshly deployed SVIs.
        for key in ("localSequence", "remoteSequence"):
            seq = entry.get(key)
            if type(seq) is not int or seq != 0:
                raise ValueError(f"VNI {vni}: expected {mac} {key} 0 (no MAC move), got {seq!r}")

        fdb = read_json("bridge", "-j", "fdb", "show", "brport", f"vxlan{vni}")
        if (not isinstance(fdb, list)
                or any(not isinstance(row, dict) or not row.get("mac") or row["mac"] == mac for row in fdb)
                # The flood entries and the port's own permanent address are there before anything is learned: a
                # remote MAC is a row FRR installed (extern_learn) with the VTEP it sits behind.
                or not any("extern_learn" in row.get("flags", []) and row.get("dst") and row["mac"] != "00:00:00:00:00:00"
                           for row in fdb)):
            raise ValueError(f"vxlan{vni}: expected a remote MAC in the kernel FDB and none for {mac}, got {fdb}")


def route_paths(route):
    return [path for group in route.get("paths", []) for path in group]


def valid(path):
    return path.get("valid") is True and not path.get("stale")


def route_targets(path):
    return {rt for rt in path.get("extendedCommunity", {}).get("string", "").split() if rt.startswith("RT:")}


def check_edge(vtep, mac, esi, asn, route_json=None):
    """Check one Type-2 route, read from the local FRR unless another speaker's JSON is passed."""
    rd = f"{vtep}:10100"
    route = json.loads(route_json) if route_json else vtysh(f"show bgp l2vpn evpn route rd {rd} mac {mac} json")
    if route.get("rd") == rd and route.get("routeType") == 2 and route.get("mac") == mac:
        for path in route_paths(route):
            if (valid(path) and path.get("esi") == esi and str(path.get("vni")) == "10100"
                    and route_targets(path) == {f"RT:{asn}:10100"}
                    and {nh.get("ip") for nh in path.get("nexthops", [])} == {vtep}):
                return
    raise ValueError(f"{rd}: expected Type-2 for {mac} on ES {esi} VNI 10100 via {vtep} with RT:{asn}:10100, got {route}")


def check_es_routes(vtep, esi, relay, vlans, route_json=None):
    """Require a peer appliance's Ethernet Segment routes as one relay delivers them: one per-VNI Ethernet A-D
    route for each stretch and no other, one per-segment Ethernet A-D route and one Type-4, each with a valid,
    non-stale path. Read from the local FRR unless the neighbor routes JSON is passed."""
    table = json.loads(route_json) if route_json else vtysh(f"show bgp l2vpn evpn neighbors {relay} routes json")
    per_vni, per_segment, segment = set(), [], []
    for rd, routes in table.items():
        if not isinstance(routes, dict) or not rd.startswith(f"{vtep}:"):
            continue
        for prefix, route in routes.items():
            paths = route.get("paths", []) if isinstance(route, dict) else []
            # The neighbor view lists paths flat; the detail views nest them in groups.
            paths = [p for group in paths for p in (group if isinstance(group, list) else [group])]
            if not any(valid(path) and not path.get("removed") for path in paths):
                continue
            # [1]:[EthTag]:[ESI]:... and [4]:[ESI]:...
            ead = re.match(r"\[1\]:\[(\d+)\]:\[([^]]*)\]:", prefix)
            if ead and ead[2] == esi:
                if int(ead[1]) == 4294967295:
                    per_segment.append(rd)
                else:
                    per_vni.add((rd, int(ead[1])))
            elif re.match(rf"\[4\]:\[{re.escape(esi)}\]:", prefix):
                segment.append(rd)
    expected = {(f"{vtep}:{10000 + int(vlan)}", 0) for vlan in vlans}
    if not expected or per_vni != expected or len(per_segment) != 1 or len(segment) != 1:
        raise ValueError(f"ES {esi} of {vtep} via {relay}: expected per-VNI Ethernet A-D {sorted(expected)}, got "
                         f"{sorted(per_vni)}; per-segment Ethernet A-D in {per_segment} and Type-4 in {segment}, "
                         "expected one each")


def check_routes(origins, kind_vteps, workload_asn, local_vtep, relay_asn, relay_peers):
    targets = {}
    origin_asns = {o["vtep"]: o["asn"] for o in origins}
    managed_vteps = set(origin_asns)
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
        if origin not in managed_vteps:
            # frr-k8s uses router-id:N as its RD. Its Type-3 NLRI identifies
            # the VTEP for every route under that RD independently of the next hop.
            origin = next((r["ip"] for p, r in routes.items() if p.startswith("[3]:")), None)
        for prefix, route in routes.items():
            if not prefix.startswith("["):
                continue
            if origin not in origin_asns:
                raise ValueError(f"{rd} {prefix}: unexpected origin {origin}")
            paths = route_paths(route)
            # Each managed VTEP peers only with the relays and has one path through each. A relay itself
            # learns routes directly.
            if origin != local_vtep:
                expected = f"{relay_asn} {origin_asns[origin]}" if local_vtep else str(origin_asns[origin])
                peers = sorted(relay_peers) if local_vtep else [origin]
                if sorted(str(path.get("peer", {}).get("peerId")) for path in paths) != peers or not all(
                        valid(path)
                        and [nh.get("ip") for nh in path.get("nexthops", [])] == [origin]
                        and path.get("aspath", {}).get("string") == expected
                        for path in paths):
                    raise ValueError(f"{rd} {prefix}: expected one valid, non-stale path from each of {peers}, "
                                     f"with next hop {origin} and AS path {expected!r}, got {paths}")
            if not prefix.startswith(("[2]:", "[3]:")):
                continue
            for path in paths:
                imet = route["routeType"] == 3
                vni = int(path["pmsi"]["label"] if imet else path["vni"])
                vtep, = [nh["ip"] for nh in path["nexthops"]]
                if origin in managed_vteps and rd != f"{vtep}:{vni}":
                    raise ValueError(f"{prefix}: got RD {rd}, expected {vtep}:{vni}")
                if not valid(path):
                    continue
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
            remote = {peer["ip"] for peer in state.get("remoteVteps", [])}
            if remote != expected:
                raise ValueError(f"VNI {vni}: installed remote VTEPs {sorted(remote)}, expected {sorted(expected)}")


if __name__ == "__main__":
    try:
        if sys.argv[1] == "local":
            print(json.dumps(local_origins(json.loads(sys.argv[2]), *sys.argv[3:])))
        elif sys.argv[1] == "edge":
            check_edge(*sys.argv[2:])
        elif sys.argv[1] == "es":
            check_es_routes(*sys.argv[2:5], sys.argv[5:])
            print("Ethernet Segment routes verified")
        elif sys.argv[1] == "anycast":
            check_anycast(sys.argv[2:])
            print("Anycast gateways verified")
        elif sys.argv[1] == "check":
            check_routes(json.loads(sys.argv[2]), json.loads(sys.argv[3]), *sys.argv[4:7], json.loads(sys.argv[7]))
        else:
            sys.exit("expected local, check, edge, es or anycast")
    except (AttributeError, KeyError, TypeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"EVPN route check failed: {exc}")
