#!/bin/sh
# Callers bound this with timeout. A Python error on unexpected JSON means "retry" or "do not flush".
until podman exec frr vtysh -d zebra -c 'show evpn es json' | python3 -c '
import json, sys
sys.exit(not any(es.get("accessPort") == sys.argv[1] and "local" in es.get("flags", [])
                 and "bypass" not in es.get("flags", []) for es in json.load(sys.stdin)))
' "$1" 2>/dev/null
do
    sleep 1
done

# Only the detailed output has the ESI; FRR 10.7 can nest the integer numMacs in "macs".
macs=$(podman exec frr vtysh -d zebra -c 'show evpn mac vni all detail json') || exit $?
stale=$(printf '%s\n' "$macs" | python3 -c '
import json, sys
print(" ".join(sorted({addr for vni in json.load(sys.stdin).values()
                       for addr, mac in vni.get("macs", {}).items()
                       if isinstance(mac, dict) and mac.get("type") == "local"
                       and mac.get("intf") == sys.argv[1] and not mac.get("esi")})))
' "$1") || exit $?
[ -n "$stale" ] || exit 0

bridge fdb flush dev trunk-br brport "$1" nopermanent || exit $?
printf 'ES_FDB_FLUSHED %s\n' "$stale"
