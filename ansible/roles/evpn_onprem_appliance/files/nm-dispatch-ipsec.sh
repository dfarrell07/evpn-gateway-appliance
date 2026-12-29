#!/bin/bash
# NetworkManager dispatcher: load the AWS connections again when the uplink gets its address late or a new one.
# Managed by the evpn_onprem_appliance role. Do not edit.
#
# Libreswan resolves left=%defaultroute once, when it loads a connection. Without a route at that moment (the site's
# router boots slower than the appliance), or after the address changes, it never tries the current address by itself.
case "$2" in
    up|down|dhcp4-change|reapply) ;;
    *) exit 0 ;;
esac

# The deploy replacing the tunnels and the teardown take this lock too, so this run and they never overlap. Everything
# below is decided under it: a teardown that removed this hook while we waited is noticed, and so is a changed address.
# The wait is short: NetworkManager runs its dispatcher scripts one at a time, so a long one holds back the others
# (so this one sorts after 90-ega-neigh-suppress and 90-ega-trunk-vlans). A deploy holding the lock resolves the address itself.
lock=/etc/ipsec.d/ega-aws.lock
exec 9>>"$lock" || exit 0
if ! flock -w 10 9; then
    logger -t ega-ipsec "the AWS connections are being replaced or removed; not checking the uplink address"
    exit 0
fi
# Removed by a teardown, or pluto not running (it resolves the address itself when it starts).
[ -e "$0" ] && [ -e /run/pluto/pluto.ctl ] || exit 0

# What Libreswan would load now: the source address towards the gateway of the first default route in the main table that
# is not over an ipsec or mast link. A first route without a gateway (point-to-point or a multipath route) means no answer:
# leave things alone, as Libreswan has none either.
gateway=$(ip -4 route show default table main 2>/dev/null | awk '
    {via = dev = ""; for (i = 1; i < NF; i++) {if ($i == "dev") dev = $(i + 1); if ($i == "via") via = $(i + 1)}}
    dev !~ /^(ipsec|mast)/ {print via; exit}')
[ -n "$gateway" ] || exit 0
route=$(ip -4 -o route get "$gateway" 2>/dev/null)
# An ip rule sending the gateway to another table: Libreswan takes no source from there, so a reload would not help.
[[ "$route" != *" table "* ]] || exit 0
src=$(sed -n 's/.* src \([0-9.]*\).*/\1/p' <<<"$route")
[ -n "$src" ] || exit 0

for conn in ega-aws-1 ega-aws-2; do
    rc=0
    status=$(timeout 30 ipsec connectionstatus "$conn" 2>/dev/null) || rc=$?
    if [ "$rc" -ne 0 ]; then
        # whack exits 21 for a connection pluto does not know: a deploy loads it. Anything else is worth a line.
        [ "$rc" -eq 21 ] || logger -t ega-ipsec "cannot read the status of $conn (exit $rc); leaving it alone"
        continue
    fi
    # 0.0.0.0/0===ADDRESS[ID]---NEXTHOP..., or ===%any without an address. Any other form is left alone.
    if [[ "$status" == *"host: unoriented"* ]]; then
        : # Libreswan will not bring it up whatever address it shows.
    elif [[ "$status" =~ ===([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)(:[0-9]+)?(\[|---) ]]; then
        # The address in use is still the one Libreswan would take, so a lease renewal never touches a working tunnel.
        [ "${BASH_REMATCH[1]}" != "$src" ] || continue
    elif [[ "$status" != *===%any* ]]; then
        logger -t ega-ipsec "status of $conn has a form not understood; leaving it alone"
        continue
    fi
    aws=$(awk -v c="conn $conn" '$0 == c {f = 1; next} /^conn / {f = 0} f && sub(/^ *right=/, "") {print; exit}' /etc/ipsec.d/ega-aws.conf)
    ip -4 route get "$aws" >/dev/null 2>&1 || continue
    logger -t ega-ipsec "loading $conn again: source address now $src"
    # listen: pluto also has to find the new address among its interfaces.
    # The commands keep the lock even if NetworkManager kills this script: a deploy or teardown never overlaps them.
    { timeout 60 ipsec listen && timeout 60 ipsec replace "$conn" && timeout 60 ipsec up --asynchronous "$conn"; } ||
        logger -t ega-ipsec "loading $conn again failed"
done
exit 0
