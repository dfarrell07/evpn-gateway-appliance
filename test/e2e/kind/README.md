# Kind scenario assets

The `kind` e2e scenario proves the production path for real: the cloud infra
role discovers frr-k8s pods from a Kubernetes API and the relay reaches BGP
Established with every kind node. The kind nodes are the unmanaged VTEP for
the production CUDN.

Select it with `EGA_SCENARIOS=kind` (or let the default discovery run it
alongside `multihoming`). `scenarios/kind.env` defines its topology
(`topology/kind.clab.yml`), inventory (`inventory/kind/`) and playbook
sequence. `EGA_STAGE=deploy` leaves the cluster and containerlab up;
`EGA_STAGE=destroy` tears both down. Any other exit destroys them.

After the first deploy, `network.evpn_gateway_test.l2_pod` checks VLAN 100. The pod's VNI
includes the appliance as a remote VTEP. The appliance selects the CUDN pod's Type-2 route via
the pod node's VTEP, and the node selects the simulated host's route via the appliance VTEP.
Each side's VXLAN FDB entry points the remote MAC at the remote VTEP.
Appliance-to-pod and bidirectional host-to-pod probes require zero loss at TTL 1 and the expected HTTP hostname.

`kind_day2` then adds VLAN 200 (staging, `10.42.2.0/24`, VNI 10200) to the staged inventory, the
simulated host and a primary CUDN, and the harness reruns the shipped deploy playbook.
`kind_day2_verify` creates the staging pod, looks up the existing production pod and repeats the
probes on both. It checks each VNI's route targets, remote VTEPs, selected host and pod MAC/IP
pairs, and FDB entries on the appliance VXLAN device and the node's source VNI. Every kind speaker
must also select the stretch's gateway IP via the appliance.
It does not measure loss during the rerun: a deploy from a new execution environment generates
new WireGuard keys and restarts the tunnel.

`network.evpn_gateway_test.monitoring` finally toggles frr-metrics and kills FRR on the appliance
and the relay, one at a time. After each crash it checks the restarted host's session metrics for
every expected peer. The appliance's remote-VTEP count for VNI 10100 must equal the number of
kind nodes. After verifying speaker discovery and relay sessions, it checks the host and pod
Type-2 routes on VLANs 100 and 200 and repeats each VLAN's traffic probes. Each simulated host
stays quiet until the pod's node has selected its route.

`entrypoint_e2e.sh` detects the kind network's `ega-kind-br` node in the
scenario topology and, before the containerlab deploy, calls
`setup-cluster.sh setup <work_dir>` here; the scenario cleanup calls its
`teardown`. The kubeconfig lands in the scenario's work dir and is passed to
the execution environment so the peer discovery can read the API.

`kind.yaml` is the cluster: kube-proxy off, the default CNI off, and
`service-lb-controller` disabled. `setup-cluster.sh` creates it as `ega-kind`
with `kindest/node:v1.36.1` on `10.89.0.0/24`, with node addresses drawn from
`10.89.0.128/25` so they stay clear of the transit gateway at `10.89.0.2`.
The chart, CRDs, and frr-k8s manifest are baked in the CI image under
`/opt/ega/e2e`. The chart pulls
`ghcr.io/ovn-kubernetes/ovn-kubernetes/ovn-kube-ubuntu:master`. The host
loads the openvswitch module, raises the inotify limits, and turns bridge
netfilter off before that chart install.

FRR in the frr-k8s manifest is `quay.io/frrouting/frr:10.4.3`. The controller
image is `quay.io/metallb/frr-k8s:main`. `setup-cluster.sh` applies
`manifests/frrconfiguration.yml` after the speakers are up, then the VTEP,
the production CUDN, and the route advertisement.

Containerlab runs the appliance, the relay (`10.100.0.1`), and the transit
gateway. The transit gateway's eth1 is attached to the `ega-kind-br` bridge.
The relay routes `10.89.0.0/24` at the gateway. `group_vars` sets
`workload_vpc_cidr` to that prefix. The scenario's playbooks run
`network.evpn_gateway_test.simulate` so the appliance gets `trunk0`, then
`network.evpn_gateway.deploy`, which discovers the frr-k8s pods in
`frr-k8s-system` (`frr_kubernetes_namespace` in the kind group_vars).

The `multihoming` scenario uses the same cluster bootstrap with the `ha`
profile. It configures FRR-K8s neighbors for both relays and provisions CUDNs
for all three stretch VNIs. Its outage checks use the pod on VLAN 100 and
query the FRR-K8s speaker on that pod's node for the Ethernet Segment and
edge MAC routes. CI creates and tears down a separate cluster for each
scenario.
