#!/usr/bin/env bash
# Invoked before teardown. Use the topology even if deploy failed before SSH was ready.
# Every log passes through redact_secrets.sh before it reaches the artifact directory.
set -euo pipefail
redact="$(dirname "$0")/redact_secrets.sh"
nodes=$(yq -r '.topology.nodes | to_entries[] | select(.value.kind != "bridge") | .key' "$1")

rc=0
for node in $nodes; do
	# Keep collecting from siblings if one container is absent or unresponsive. The per-node bound
	# covers the six vtysh calls at 5 s each plus the other probes; the caller's bound is that per node plus the kind read.
	timeout -k 1 45 podman exec -i "clab-$2-$node" timeout -k 1 40 sh -s 2>&1 <<'NODE' | "$redact" >"$EGA_ARTIFACT_DIR/$node.log" || rc=1
failed=0
probe() { "$@" || failed=1; }
probe uname -r
probe cat /proc/loadavg
probe ip -d link show
probe ip addr show
probe ip route show table all
probe ip rule show
probe ip nexthop show
probe ip neigh show
probe bridge fdb show
probe bridge vlan show
for unit in frr-container frr-metrics ipsec NetworkManager; do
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
# A node without podman has no FRR container to read, which is not a collection failure.
if command -v podman >/dev/null; then
	if podman container exists frr; then
		# Best effort: this reads the frr container that exists now, which may have replaced the
		# one that failed (frr-container.service restarts it), so its crash log can be missing.
		# A daemon that aborted (for example an mgmtd assertion, which vtysh reports only as a lost
		# connection) leaves its assertion and backtrace in FRR's crash log. Read it first and bound
		# each vtysh call, so a hung vtysh cannot cost the crash log.
		probe podman exec frr sh -c 'for f in /var/tmp/frr/*/crashlog; do [ -e "$f" ] || continue; echo "== $f"; cat "$f"; done'
		probe timeout 5 podman exec frr vtysh -c 'show version'
		probe timeout 5 podman exec frr vtysh -c 'show bgp summary'
		probe timeout 5 podman exec frr vtysh -c 'show bgp l2vpn evpn route'
		probe timeout 5 podman exec frr vtysh -c 'show evpn vni'
		probe timeout 5 podman exec frr vtysh -c 'show evpn es'
		probe timeout 5 podman exec frr vtysh -c 'show evpn mac vni all'
	elif [ "$?" -ne 1 ]; then
		failed=1  # podman failed to check whether the optional container exists
	fi
fi
exit "$failed"
NODE
done
if [ -f "$EGA_WORK_DIR/kind-cluster" ]; then
	timeout -k 1 10 kubectl --kubeconfig "$EGA_WORK_DIR/kubeconfig" -n frr-k8s-system logs \
		-l app=frr-k8s -c frr --tail=150 --prefix --ignore-errors=true \
		2>&1 | "$redact" >"$EGA_ARTIFACT_DIR/frr-k8s.log" || rc=1
fi
exit "$rc"
