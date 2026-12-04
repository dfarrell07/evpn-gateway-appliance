#!/bin/sh
# Callers bound the entire operation with timeout; python3 ships in the appliance.
until es=$(podman exec frr vtysh -d zebra -c 'show evpn es json') &&
    printf '%s\n' "$es" | python3 -c '
import json, sys
entries = json.load(sys.stdin)
sys.exit(not (isinstance(entries, list) and any(
    isinstance(es, dict) and es.get("accessPort") == sys.argv[1]
    and isinstance(es.get("flags"), list)
    and "local" in es["flags"] and "bypass" not in es["flags"]
    for es in entries)))
' "$1" 2>/dev/null
do
    sleep 1
done

# FRR 10.4/master include ESI only in the detailed MAC output.
macs=$(podman exec frr vtysh -d zebra -c 'show evpn mac vni all detail json') || exit $?
stale=$(printf '%s\n' "$macs" | python3 -c '
import json, sys
# FRR 10.7 can nest the integer numMacs inside "macs"; skip non-object entries.
print(" ".join(sorted({
    addr for vni in json.load(sys.stdin).values() if isinstance(vni, dict)
    for addr, mac in (vni.get("macs") if isinstance(vni.get("macs"), dict) else {}).items()
    if isinstance(mac, dict) and mac.get("type") == "local" and mac.get("intf") == sys.argv[1]
    and mac.get("esi") in (None, "", "00:00:00:00:00:00:00:00:00:00")})))
' "$1") || exit $?
[ -n "$stale" ] || exit 0

bridge fdb flush dev trunk-br brport "$1" nopermanent || exit $?
printf 'ES_FDB_FLUSHED %s\n' "$stale"
