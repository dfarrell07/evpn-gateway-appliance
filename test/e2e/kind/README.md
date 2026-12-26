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
`network.evpn_gateway_test.evpn_l2_reachability`
with an agnhost pod on the primary CUDN. The appliance must select the pod's Type-2 route
via the pod node's VTEP, and that node the simulated host's route via the appliance VTEP.
Each side's VXLAN FDB entry must point the remote MAC at the remote VTEP, and no entry
for it may be kernel-learned, before or after the traffic. Ping at TTL 1, HTTP and UDP must
then pass between the host and the pod in both directions. Each ping first waits for a
reply, then every echo of one five-echo batch must be answered once.

A ping from the pod at its own MTU, read from the pod at run time and capped at the path budget
(1370 bytes: `wg0`'s 1420 less VXLAN's 50), must arrive with DF set, and no IPv4 fragment may come
off `wg0` on the appliance or relay. Where the inventory declares the workload MTU
(`evpn_preflight_workload_mtu`), the pod's MTU must equal it. Known gap (CORENET-7514): with a pod
MTU above the budget the tunnel fragments a larger packet instead of dropping it, and no size between
the budget and the pod's MTU is checked. With the inventory's 1370-byte pod MTU the frame is
1370 bytes, exactly the budget, so the check fails if `wg0`'s MTU is cut at all.

A 3000-byte ping, which the pod itself splits, must reach the host. This check passes only in
this lab: the check turns bridge netfilter off in each node for the ping, and with it on the
kernel drops such datagrams on the EVPN bridge. It reads each node's setting first and puts it
back afterwards, whether or not the ping passes, so the checks that follow run with the node's
own setting. Its replies are not checked. Known gap (CORENET-7514): the cleared setting differs
from a production node's, which is not tested, so the check shows the forwarding path carries
fragments, not that production nodes forward them.

`network.evpn_gateway_test.kind_day2` then adds VLAN 200 (staging, `10.42.2.0/24`, VNI 10200)
to the staged inventory, the simulated on-prem side and a new primary CUDN, and the harness
reruns the shipped deploy playbook. `evpn_routes` runs again for both stretches, then
`kind_day2_verify` puts a pod on each and repeats the checks above for staging. Each simulated
host's broadcast must reach every node on its own VNI only, and each pod's broadcast its own
simulated host only. It does not measure loss during the rerun. The rerun runs from a new
execution environment and must leave the WireGuard state of the appliance, and the private key of the relay, alone: `kind_day2` records,
on each, the SHA-256 of `/etc/wireguard/wg0.conf`, the SHA-256 of the private key in it and the
`wg-quick@wg0` unit's `InvocationID` and `ActiveEnterTimestamp` (no key is printed), and
`kind_day2_verify` fails if any differs on the appliance, which a key rotation, a rewritten config or a tunnel
restart would cause, and if the relay's key differs: the relay's config lists the stretches in
`AllowedIPs`, so the staging stretch rewrites it and restarts its unit by design.

`network.evpn_gateway_test.kind_cudn_lifecycle` then deletes the production CUDN. The appliance
must forget the workload VTEPs in its VNI and keep staging's. The CUDN is recreated from the
definition the cluster held, and numbered pings from staging's simulated host to a staging
pod run throughout and may lose none. `evpn_routes` then runs again, and the pre-crash check
of `kind_restarts` below proves traffic on the recreated CUDN.

`network.evpn_gateway_test.kind_restarts` finally kills FRR on the appliance and then on the
relay. After each crash every new session must be Established with prefixes received and the
health check must pass. The relay must again select each simulated host's route from the
restarted appliance, and both stretches must pass the reachability checks on non-stale routes
with no scripted ARP and no warm-up packet from the simulated hosts. Nothing observes the routes
while FRR is down, so this shows recovery after a crash, not that graceful
restart preserved the routes. Without the ARP, the appliance must still hold each simulated
host's MAC, which its bridge ages out after 300 s of silence. The harness refreshes and verifies
the host bindings immediately before each crash. A recovery check fails if 240 s have elapsed
since that refresh started.

Before each crash, the play's reachability checks also cover
the MTU controls of the Internet transport (`evpn_transport_mtu_mode: unsafe`, which the kind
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
`ghcr.io/ovn-kubernetes/ovn-kubernetes/ovn-kube-ubuntu` at the digest in `setup-cluster.sh`. The host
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
addresses. Its Ansible test creates a probe pod on each stretch, pings each stretch's gateway and
edge from its pod, samples loss through faults on VLAN 100 and checks the Ethernet Segment and edge MAC routes in the FRR-K8s speaker
on that pod's node. Each scenario gets its own cluster lifecycle.
