# Kind scenario assets

The `kind` e2e scenario proves the production path for real: the cloud infra
role discovers frr-k8s pods from a Kubernetes API and the relay reaches BGP
Established with every kind node. The kind nodes are the unmanaged VTEP for
the production CUDN.

Select it with `EGA_SCENARIOS=kind` (or let the default discovery run it
alongside `emulated`). `scenarios/kind.env` defines its topology
(`topology/kind.clab.yml`), inventory (`inventory/kind/`) and playbook
sequence. `EGA_STAGE=deploy` leaves the cluster and containerlab up;
`EGA_STAGE=destroy` tears both down. Any other exit destroys them.

After the deploy (which keeps the health checks fabric-only — the
workload-dependent validations need the test fixtures below), the sequence
runs `network.evpn_gateway_test.evpn_cudn_fixture` — the primary CUDN and
its route advertisements applied as post-deploy test fixtures —, the strict
`network.evpn_gateway.health_check` — which asserts the workload state the
fixtures produce —, and
`network.evpn_gateway_test.evpn_l2_reachability`:
an agnhost pod on the primary CUDN whose type-2 route and stretched address
the appliance must reach.

The same play checks the MTU controls of the Internet transport (`evpn_transport_mtu_mode: unsafe`, which the kind
inventory sets; `evpn_l2_mtu.yml`). The CUDN's MTU is 1370, `wg0`'s 1420 less VXLAN's 50, and the
inventory declares it as `evpn_preflight_workload_mtu`. The pod's interface MTU, read from the pod,
must equal it and the MTU of the appliance's trunk bridge and every VXLAN device. From the simulated
host, an ICMP packet of the pod's MTU must reach the pod with DF set and clear, one byte more must be
dropped by the appliance (its drop counter must move), and a TCP connection to the pod must pass the
MSS clamp (its counter must move) and settle on an MSS that fits. The pod's own packets at its MTU must
reach the host and be answered. Known gaps: the TCP MSS the pod announces is also bounded by the pod's
own MTU, so only the clamp counter shows the appliance acted (that the rule matched, not that it rewrote the MSS: the emulated lane, whose workloads run at 1500, shows the rewrite); and the pod cannot ask for DF, so the
pod-to-host direction shows delivery at the MTU, not the drop above it.

`entrypoint_e2e.sh` detects the kind network's `ega-kind-br` node in the
scenario topology and, before the containerlab deploy, calls
`setup-cluster.sh setup <work_dir> <cluster-name> <relay_ips>` here, deriving
the cluster name `ega-<scenario>` from the scenario and reading relay private
IPs from the scenario inventory; the scenario cleanup calls its `teardown`
with the same name. The kubeconfig lands in the scenario's work
dir and is passed to the execution environment so the peer discovery can
read the API.

`kind.yaml` is the cluster: kube-proxy off, the default CNI off, and
`service-lb-controller` disabled. `setup-cluster.sh` names both the cluster
and its podman network `ega-<scenario>` (via `KIND_EXPERIMENTAL_PODMAN_NETWORK`)
and creates them with `kindest/node:v1.36.1` on `10.89.0.0/24`, with node
addresses drawn from `10.89.0.128/25` so they stay clear of the transit
gateway at `10.89.0.2`.
The chart, CRDs, and frr-k8s manifest are baked in the CI image under
`/opt/ega/e2e`. The chart pulls
`ghcr.io/ovn-kubernetes/ovn-kubernetes/ovn-kube-ubuntu:master`. The host
loads the openvswitch module, raises the inotify limits, and turns bridge
netfilter off before that chart install.

FRR in the frr-k8s manifest is `quay.io/frrouting/frr:10.4.3`. The controller
image is `quay.io/metallb/frr-k8s:main`. `setup-cluster.sh` applies
`manifests/frrconfiguration.yml` after the speakers are up, then the VTEP.
The CUDN and route advertisements are NOT cluster setup: the production
deploy must succeed without them, so `evpn_kind_workload`'s `cudn` tasks
apply them as post-deploy fixtures.

Containerlab runs the appliance, the relay (`10.100.0.1`), and the transit
gateway. The transit gateway's eth1 is attached to the `ega-kind-br` bridge.
The relay routes `10.89.0.0/24` at the gateway. `group_vars` sets
`evpn_aws_workload_vpc_cidr` to that prefix. The scenario's playbooks run
`network.evpn_gateway_test.simulate` so the appliance gets `trunk0`, then
`network.evpn_gateway.deploy`, which discovers the frr-k8s pods in
`frr-k8s-system` (`evpn_bgp_workload_namespace` in the kind group_vars).

The `multihoming` scenario uses the same cluster bootstrap with both relay
addresses. Its Ansible test creates a pod on the production stretch (VLAN 100)
and checks the Ethernet Segment and edge MAC routes in the FRR-K8s speaker
on that pod's node. Each scenario gets its own cluster lifecycle.
