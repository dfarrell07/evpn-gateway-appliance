#!/usr/bin/env bash
# Invoked before teardown. Use the topology even if deploy failed before SSH was ready.
set -eu
nodes=$(yq -r '.topology.nodes | to_entries[] | select(.value.kind != "bridge") | .key' "$1")
# A passing rerun must not publish an earlier failure's logs.
if [ "${3:-}" = --clean ]; then
	for node in $nodes frr-k8s; do
		rm -f -- "$EGA_ARTIFACT_DIR/$node.log"
	done
	exit 0
fi

rc=0
for node in $nodes; do
	# Keep collecting from siblings if one container is absent or unresponsive.
	timeout -k 1 10 podman exec -i "clab-$2-$node" timeout -k 1 8 sh -s \
		>"$EGA_ARTIFACT_DIR/$node.log" 2>&1 <<'NODE' || rc=1
failed=0
probe() { "$@" || failed=1; }
probe ip link show
probe ip addr show
probe ip route show table all
probe ip neigh show
probe bridge fdb show
probe bridge vlan show
for unit in frr-container frr-metrics ipsec; do
	probe journalctl -b -n 150 --no-pager -u "$unit"
done
probe ip xfrm policy
if [ -e /proc/net/xfrm_stat ]; then
	probe cat /proc/net/xfrm_stat
fi
# Operational views only. Raw FRR and WireGuard configuration can contain secrets.
if command -v wg >/dev/null; then
	probe env WG_HIDE_KEYS=always wg show
fi
if podman container exists frr; then
	probe podman exec frr vtysh -c 'show bgp summary' -c 'show bgp l2vpn evpn route' -c 'show evpn vni'
elif [ "$?" -ne 1 ]; then
	failed=1  # podman failed to check whether the optional container exists
fi
exit "$failed"
NODE
done
if [ -f "$EGA_WORK_DIR/kind-cluster" ]; then
	timeout -k 1 10 kubectl --kubeconfig "$EGA_WORK_DIR/kubeconfig" -n frr-k8s-system logs \
		-l app=frr-k8s -c frr --tail=150 --prefix --ignore-errors=true \
		>"$EGA_ARTIFACT_DIR/frr-k8s.log" 2>&1 || rc=1
fi
exit "$rc"
