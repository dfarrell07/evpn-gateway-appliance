#!/bin/sh
# Hold the access NIC down while every EVPN uplink is down: es-uplink.sh NIC UPLINK...
# FRR asks the kernel for this itself (protodown), but no Ethernet driver in Linux supports protodown.
# The marker keeps this from raising a link that an administrator took down.
nic=$1
shift
held=/run/ega-es-uplink.$nic
release() {
    [ ! -e "$held" ] || {
        if ip link set dev "$nic" up; then
            rm "$held" && echo "ES_UPLINK access link $nic set up"
        elif ! ip link show dev "$nic" > /dev/null 2>&1; then
            # A NIC that was removed or renamed while held has nothing left to raise; keeping the marker would fail every stop.
            rm -f "$held"
        else
            return 1
        fi
    }
}
if [ "${1:-}" = --release ]; then
    # Every held NIC: a deploy that changes the NIC stops the old service with the new unit's command.
    status=0
    for held in /run/ega-es-uplink.*; do
        nic=${held#/run/ega-es-uplink.}
        release || status=1
    done
    exit "$status"
fi
down_samples=0
while :; do
    uplink_up=
    for uplink in "$@"; do
        # Unreadable when the uplink is administratively down or missing.
        [ "$(cat "/sys/class/net/$uplink/carrier" 2>/dev/null)" != 1 ] || uplink_up=1
    done
    if [ -n "$uplink_up" ]; then
        down_samples=0
        release
    # Two samples in a row, so that one brief flap does not drop the site link.
    elif down_samples=$((down_samples + 1)) && [ "$down_samples" -ge 2 ] &&
        [ -n "$(ip -o link show dev "$nic" up 2>/dev/null)" ]; then
        : > "$held" && ip link set dev "$nic" down && echo "ES_UPLINK access link $nic set down"
    fi
    sleep 5
done
