"""Check one workload IMET route's targets, VNI import and kernel flood entry on the appliance."""

import json
import subprocess
import sys


def read_json(*command):
    return json.loads(subprocess.check_output(command, text=True, timeout=10))


def vtysh(command):
    return read_json("podman", "exec", "frr", "vtysh", "-c", command)


def valid_paths(table, prefix):
    paths = [path for group in table[prefix]["paths"] for path in group]
    if not paths or any(path.get("valid") is not True or path.get("stale") for path in paths):
        raise ValueError(f"{prefix} has no paths or a stale or invalid one")
    return paths


def require_target(paths, where, target):
    for path in paths:
        targets = {value for value in path["extendedCommunity"]["string"].split() if value.startswith("RT:")}
        if targets != {f"RT:{target}"}:
            raise ValueError(f"{where} has route targets {sorted(targets)}, expected RT:{target}")


mode, workload, appliance, vni, target = sys.argv[1:]
imported = mode != "foreign"
rd = f"{workload}:{vni}"
prefix = f"[3]:[0]:[32]:[{workload}]"
try:
    # The appliance must hold the workload's advertisement, with exactly the expected target.
    paths = valid_paths(vtysh(f"show bgp l2vpn evpn route rd {rd} type 3 json")[rd], prefix)
    require_target(paths, rd, target)

    # FRR returns {} for an unknown VNI: the appliance's own route proves the table is real.
    vni_table = vtysh(f"show bgp l2vpn evpn route vni {vni} type 3 json")
    valid_paths(vni_table, f"[3]:[0]:[32]:[{appliance}]")
    if (prefix in vni_table) != imported:
        raise ValueError(f"workload route in VNI {vni}: {prefix in vni_table}")
    if imported:
        require_target(valid_paths(vni_table, prefix), f"VNI {vni}", target)
    fdb = read_json("bridge", "-j", "fdb", "show", "dev", f"vxlan{vni}")
    flood = any(row["mac"] == "00:00:00:00:00:00" and row.get("dst") == workload for row in fdb)
    if flood != imported:
        raise ValueError(f"workload flood entry on vxlan{vni}: {flood}")
except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
    sys.exit(f"{mode} IMET {rd}, expected RT {target}: {error}")
state = "present" if imported else "absent"
print(f"{mode} IMET {rd} received with RT {target}, VNI route and flood entry {state}")
