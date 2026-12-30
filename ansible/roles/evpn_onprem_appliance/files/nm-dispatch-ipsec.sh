#!/bin/sh
# Managed by the evpn_onprem_appliance role.
case "$2" in
    up|down|dhcp4-change|reapply) exec systemctl --no-block --job-mode=fail start ega-ipsec-reconcile.service ;;
esac
