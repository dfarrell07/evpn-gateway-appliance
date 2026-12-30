#!/usr/bin/env bash
# Kind cluster lifecycle for the kind e2e scenario. Runs inside the privileged
# CI image with the host runtime socket, so kind's node containers, the podman
# network, and the host kernel modules are all host-side.
#
# usage: setup-cluster.sh <setup|teardown> <work_dir> <cluster-name> <relay-ips|auto>
#
# setup creates the podman network (the containerlab bridge node ega-kind-br),
# the kind cluster, and the ovn-kubernetes chart with frr-k8s and the EVPN
# VTEP/CUDN/route advertisements. The kubeconfig lands in <work_dir>/kubeconfig;
# it renders one frr-k8s neighbor per relay address passed on setup.
# teardown removes the cluster and the network; the trailing auto mode is the
# entrypoint trap's, marker-gated so it only removes what this run created.
set -euo pipefail

# kind's node containers are siblings on the host runtime; without this kind looks for docker.
export KIND_EXPERIMENTAL_PROVIDER=podman

cmd="${1:?usage: setup-cluster.sh <setup|teardown> <work_dir> <cluster-name> <relay-ips|auto>}"
work_dir="${2:?usage: setup-cluster.sh <setup|teardown> <work_dir> <cluster-name> <relay-ips|auto>}"
cluster="${3:?usage: setup-cluster.sh <setup|teardown> <work_dir> <cluster-name> <relay-ips|auto>}"
mode="${4:-}"
self_dir="$(cd "$(dirname "$0")" && pwd)"

# The podman network carries the same scenario-derived name as the cluster: both are
# reserved to this lane, so teardown reclaims each by its name alone.
network="$cluster"
export KIND_EXPERIMENTAL_PODMAN_NETWORK="$network"

kubeconfig="${work_dir}/kubeconfig"
# The TGW owns 10.89.0.2 on this bridge; kind nodes draw from the upper half of the prefix.
kind_prefix=10.89.0.0/24
kind_tgw_ip=10.89.0.2
kind_bridge=ega-kind-br

teardown() {
	# Explicit destroy ignores markers (a wiped work dir must not strand the lab); the auto cleanup stays marker-gated.
	if [ "${mode}" != auto ] || [ -f "${work_dir}/kind-cluster" ]; then
		clusters="$(kind get clusters)" # a failed listing is an error, not "absent"
		if grep -Fqx -- "$cluster" <<< "$clusters"; then
			# The cluster name is reserved to this lane on this runtime (scenario runs are serialized); destroy deletes by name alone, with no kubeconfig/API check.
			kind delete cluster --name "$cluster" --kubeconfig "$kubeconfig"
		fi
	fi
	rm -f "${work_dir}/kind-cluster"

	# Reclaim the network by its reserved scenario-derived name: explicit destroy
	# trusts the name alone; the trap's auto cleanup still needs the marker.
	local names ls_rc
	if [ "${mode}" != auto ] || [ -f "${work_dir}/kind-network" ]; then
		# A checked listing keeps a remote/API failure an error instead of
		# letting it masquerade as absence the way `podman network exists` does.
		ls_rc=0
		names="$(podman network ls --format '{{.Name}}')" || ls_rc=$?
		[ "${ls_rc}" -eq 0 ] || return "${ls_rc}"
		if grep -Fqx -- "$network" <<< "$names"; then
			podman network rm "$network"
		fi
	fi
	rm -f "${work_dir}/kind-network"
}

# One best-effort pass over what setup changed: a restore that fails prints the command to run by hand
# instead of failing the teardown or keeping state for a retry. What another owner has since changed stays.
restore_host() {
	local state="$work_dir/host-state" tool setting
	[[ -d $state ]] || return 0
	for tool in iptables ip6tables; do
		if [[ -f $state/$tool-jump ]]; then
			"$tool" -D FORWARD -j DOCKER-USER || echo "warning: could not run: $tool -D FORWARD -j DOCKER-USER" >&2
		fi
		if [[ -f $state/$tool-chain ]]; then
			# -X refuses a chain that holds rules or is referenced.
			"$tool" -X DOCKER-USER || echo "warning: could not run: $tool -X DOCKER-USER" >&2
		fi
	done
	if [[ -f $state/sysctl ]]; then
		while read -r setting; do
			sysctl -w "$setting" || echo "warning: could not run: sysctl -w $setting" >&2
		done < "$state/sysctl"
	fi
	rm -rf "$state"
}

case "$cmd" in
	teardown)
		case "$mode" in
			auto | manual) ;;
			*) echo "setup-cluster: teardown mode must be auto or manual" >&2 ; exit 2 ;;
		esac
		trap restore_host EXIT # also when deleting the cluster or network fails
		teardown
		exit 0
		;;
	setup)
		relay_ips="${mode:?setup-cluster: setup requires relay addresses}"
		# Markers are strictly per-run: never inherit an earlier run's, or the
		# trap's auto cleanup would remove that run's lab on this run's failure.
		rm -f "${work_dir}/kind-cluster" "${work_dir}/kind-network"
		;;
	*)
		echo "setup-cluster: unknown command: $cmd" >&2
		exit 2
		;;
esac

# Host kernel tuning: inotify limits for ovnkube-node, bridge netfilter off
# for route advertisements. These sysctls are global, so they apply from inside
# the privileged CI image; the modules themselves are loaded on the host by
# run.sh (their packages live in the host's own repos).
state="$work_dir/host-state"
mkdir "$state" || { echo "setup-cluster: destroy the retained lab first" >&2; exit 1; }
tune() {
	local current
	current="$(sysctl -n "$1")"
	if (( current < $2 || ($2 == 0 && current != 0) )); then
		echo "$1=$current" >> "$state/sysctl"
		sysctl -w "$1=$2"
	fi
}
tune fs.inotify.max_user_watches 524288
tune fs.inotify.max_user_instances 512
if sysctl -n net.bridge.bridge-nf-call-iptables >/dev/null 2>&1; then
	tune net.bridge.bridge-nf-call-iptables 0
	tune net.bridge.bridge-nf-call-ip6tables 0
fi

# In RHEL/CentOS 10, podman integrates natively with nft and does not create the
# iptables compatible rule layout that containerlab expects when adding its own rules.
# The alternative is to use `--skip-post-deploy` or to create the rules manually as we
# do here.
for tool in iptables ip6tables; do
	if "$tool" -N DOCKER-USER 2>/dev/null; then touch "$state/$tool-chain"; fi
	if ! "$tool" -C FORWARD -j DOCKER-USER 2>/dev/null; then
		"$tool" -I FORWARD -j DOCKER-USER
		touch "$state/$tool-jump"
	fi
done

# Mark the network as this run's, so teardown removes only what it created.
# The bridge must exist before the clab topology's host-side veth is enslaved
# to it after the deploy.
podman network create --driver bridge --interface-name "$kind_bridge" \
	--subnet "$kind_prefix" --gateway 10.89.0.1 \
	--ip-range 10.89.0.128/25 "$network"
touch "${work_dir}/kind-network"

# ovn-kubernetes v1.4.0 chart: multi-network CRDs first (FRRConfiguration must
# exist before ovnkube-node's informer), then frr-k8s, then the relay FRRConfiguration.
e2e_inputs="${EGA_E2E_INPUTS:-/opt/ega/e2e}"
chart="${e2e_inputs}/ovnk-helm"
crds="${e2e_inputs}/manifests"

# Refuse to reuse a cluster with this name: it may belong to someone else.
# A failed cluster listing is an error, not "no such cluster".
clusters="$(kind get clusters)"
if grep -Fqx -- "$cluster" <<< "$clusters"; then
	echo "setup-cluster: cluster ${cluster} already exists; destroy it first" >&2
	exit 1
fi

# Mark this run as the cluster's owner from now on, so the entrypoint trap's
# auto cleanup removes it even if this setup fails part-way through.
touch "${work_dir}/kind-cluster"
echo ">> kind cluster ${cluster}"
kind create cluster \
	--name "$cluster" \
	--kubeconfig "$kubeconfig" \
	--image kindest/node:v1.36.1 \
	--config "${self_dir}/kind.yaml"

# A failed or empty node list would silently skip the route setup.
nodes="$(kind get nodes --name "$cluster")"
[ -n "$nodes" ] || { echo "setup-cluster: no nodes for cluster ${cluster}" >&2; exit 1; }
while IFS= read -r node; do
	[ -n "$node" ] || continue
	podman exec "$node" sysctl --ignore net.ipv6.conf.all.disable_ipv6=0
	podman exec "$node" sysctl --ignore net.ipv4.conf.all.forwarding=1
	podman exec "$node" ip route replace 10.100.0.0/16 via "$kind_tgw_ip"
	podman exec "$node" ip route replace 10.44.44.0/24 via "$kind_tgw_ip"
done <<< "$nodes"

api="$(kind get kubeconfig --internal --name "$cluster" | awk '/server:/ { print $2; exit }')"
cp_node="${api#*//}"
cp_node="${cp_node%:*}"
cp_ip="$(podman inspect -f "{{(index .NetworkSettings.Networks \"$network\").IPAddress}}" "$cp_node")"
[ -n "$cp_ip" ] || { echo "setup-cluster: no kind-network IP for ${cp_node}" >&2; exit 1; }
api="${api/${cp_node}/${cp_ip}}"

# The chart's pods pull their image into every fresh kind node; ghcr.io
# rate-limits repeated anonymous pulls, so load it from the host instead.
# kind load docker-image shells out to docker even under the podman provider;
# the image-archive path has no such dependency.
# ovn-kube-ubuntu:master. Archive by tag because kind imports the archive's tag.
chart_image="ghcr.io/ovn-kubernetes/ovn-kubernetes/ovn-kube-ubuntu@sha256:e75709a9d6649495d80d8eb82eff975631f470bdd5e7b37409b11da4df6679ca"
echo ">> loading $chart_image"
chart_tag="ega-${chart_image##*:}"
podman pull "$chart_image"
podman tag "$chart_image" "${chart_image%@*}:$chart_tag"
image_tar="${work_dir}/ovn-kube-ubuntu.tar"
podman save -o "$image_tar" "${chart_image%@*}:$chart_tag"
kind load image-archive --name "$cluster" "$image_tar"
agnhost_image="registry.k8s.io/e2e-test-images/agnhost:2.43"
podman image exists "$agnhost_image" || podman pull "$agnhost_image"
podman save -o "${work_dir}/agnhost.tar" "$agnhost_image"
kind load image-archive --name "$cluster" "${work_dir}/agnhost.tar"

echo ">> multi-network CRDs"
kubectl --kubeconfig "$kubeconfig" apply \
	-f "${crds}/network-attachment-definition.yaml" \
	-f "${crds}/multi-networkpolicy.yaml" \
	-f "${crds}/ipamclaims.yaml"
kubectl --kubeconfig "$kubeconfig" wait --for=condition=Established --timeout=60s \
	crd/network-attachment-definitions.k8s.cni.cncf.io \
	crd/multi-networkpolicies.k8s.cni.cncf.io \
	crd/ipamclaims.k8s.cni.cncf.io

echo ">> frr-k8s"
# bgpd must listen on 179 for the relay's dial; the node RBAC rule is in the baked chart.
sed 's/-p 0/-p 179/' "${crds}/frr-k8s.yaml" > "${work_dir}/frr-k8s.yaml"
kubectl --kubeconfig "$kubeconfig" apply -f "${work_dir}/frr-k8s.yaml"
kubectl --kubeconfig "$kubeconfig" wait --for=condition=Established --timeout=60s \
	crd/frrconfigurations.frrk8s.metallb.io

echo ">> helm ovn-kubernetes (${api})"
helm upgrade --install ovn-kubernetes "$chart" \
	--kubeconfig "$kubeconfig" \
	-f "${chart}/values-single-node-zone.yaml" \
	--set-string "k8sAPIServer=${api}" \
	--set-string "global.image.tag=$chart_tag" \
	--set global.gatewayMode=local \
	--set global.enableMultiNetwork=true \
	--set global.enableNetworkSegmentation=true \
	--set global.enableRouteAdvertisements=true \
	--set global.enableEVPN=true \
	--set global.enablePreconfiguredUDNAddresses=true

rollout() {
	local ns="$1" obj="$2" timeout="$3"
	if kubectl --kubeconfig "$kubeconfig" -n "$ns" rollout status "$obj" --timeout="$timeout"; then
		return 0
	fi
	echo "setup-cluster: ${ns}/${obj} did not become ready" >&2
	kubectl --kubeconfig "$kubeconfig" -n "$ns" get pods -o wide >&2 || true
	return 1
}

# A failed or empty workload list would silently skip the rollout checks.
ovn_objects="$(kubectl --kubeconfig "$kubeconfig" -n ovn-kubernetes get daemonset,deployment -o name)"
[ -n "$ovn_objects" ] || { echo "setup-cluster: no ovn-kubernetes workloads found" >&2; exit 1; }
while IFS= read -r obj; do
	[ -n "$obj" ] || continue
	rollout ovn-kubernetes "$obj" 600s
done <<< "$ovn_objects"

echo ">> frr-k8s ready"
rollout frr-k8s-system deployment/frr-k8s-statuscleaner 180s
rollout frr-k8s-system daemonset/frr-k8s-daemon 180s

# Keep the yq variable references literal.
# shellcheck disable=SC2016
EGA_KIND_RELAY_IPS="$relay_ips" yq '
  .spec.bgp.routers[0].neighbors[0] as $neighbor |
  (strenv(EGA_KIND_RELAY_IPS) | split(" ")) as $relays |
  .spec.bgp.routers[0].neighbors =
    ($relays | map($neighbor * {"address": .})) |
  with(.spec.bgp | select(($relays | length) == 2);
    .bfdProfiles = [{"name": "relay-ha"}] | .routers[0].neighbors[].bfdProfile = "relay-ha")
' "${self_dir}/manifests/frrconfiguration.yml" > "${work_dir}/frrconfiguration.yml"
kubectl --kubeconfig "$kubeconfig" apply -f "${work_dir}/frrconfiguration.yml"
kubectl --kubeconfig "$kubeconfig" -n frr-k8s-system wait --for=condition=Ready pod -l app=frr-k8s --timeout=180s

echo ">> evpn VTEP"
kubectl --kubeconfig "$kubeconfig" apply \
	-f "${self_dir}/manifests/ega-evpn-namespace.yml" \
	-f "${self_dir}/manifests/ega-evpn-vtep.yml"
kubectl --kubeconfig "$kubeconfig" wait --for=condition=Accepted vtep/ega-vtep --timeout=180s
echo ">> VTEP accepted"
