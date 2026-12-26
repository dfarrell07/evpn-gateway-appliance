#!/bin/sh
# Hold the access NIC down while every EVPN uplink is down: es-uplink.sh NIC UPLINK...
# FRR asks the kernel for this itself (protodown), but no Ethernet driver in Linux supports protodown.
# The marker keeps this from raising a link that an administrator took down.
nic=$1
shift
held=/run/ega-es-uplink.$nic
release() {
    [ ! -e "$held" ] || { ip link set dev "$nic" up && rm "$held" && echo "ES_UPLINK access link $nic set up"; }
}
if [ "${1:-}" = --release ]; then
    # Every held NIC: a deploy that changes the NIC stops the old service with the new unit's command.
    for held in /run/ega-es-uplink.*; do
        nic=${held#/run/ega-es-uplink.}
        release
    done
    exit
fi
while :; do
    uplink_up=
    for uplink in "$@"; do
        # Unreadable when the uplink is administratively down or missing.
        [ "$(cat "/sys/class/net/$uplink/carrier" 2>/dev/null)" != 1 ] || uplink_up=1
    done
    if [ -n "$uplink_up" ]; then
        release
    elif [ -n "$(ip -o link show dev "$nic" up 2>/dev/null)" ]; then
        : > "$held" && ip link set dev "$nic" down && echo "ES_UPLINK access link $nic set down"
    fi
    sleep 5
done
