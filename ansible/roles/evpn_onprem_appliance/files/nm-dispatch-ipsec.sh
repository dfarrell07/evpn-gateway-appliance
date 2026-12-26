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

for conn in ega-aws-1 ega-aws-2; do
    # Pluto not running yet: it resolves the address itself when it starts.
    status=$(timeout 30 ipsec connectionstatus "$conn" 2>/dev/null) || exit 0
    # 0.0.0.0/0===ADDRESS, or ===%any without one. No === : a deploy has not loaded it yet, so leave it to the deploy.
    [[ "$status" == *===* ]] || continue
    # An address that is still on this host needs nothing, so a lease renewal never touches a working tunnel.
    [[ "$status" =~ ===([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+) && -n "$(ip -4 -o address show to "${BASH_REMATCH[1]}")" ]] && continue
    aws=$(awk -v c="conn $conn" '$0 == c {f = 1; next} /^conn / {f = 0} f && sub(/^ *right=/, "") {print; exit}' /etc/ipsec.d/ega-aws.conf)
    ip -4 route get "$aws" >/dev/null 2>&1 || continue
    # listen: pluto also has to find the new address among its interfaces.
    timeout 60 ipsec listen && timeout 60 ipsec replace "$conn" && timeout 60 ipsec up --asynchronous "$conn"
done
exit 0
