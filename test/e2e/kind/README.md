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
`workload_vpc_cidr` to that prefix. The deploy skips the nodes' post-deploy
stage (see the topology header). The scenario's playbooks run
`network.evpn_gateway_test.simulate` so the appliance gets `trunk0`, then
`network.evpn_gateway.deploy`, which discovers the frr-k8s pods in
`frr-k8s-system` (`frr_kubernetes_namespace` in the kind group_vars).

For 7508's route and L2 checks, `manifests/ega-evpn-cudn.yml` adds a staging CUDN on VNI 10200
beside production's 10100, each with a named agnhost pod (`manifests/ega-evpn-probes.yml`), and
each reserves `.1` for the appliance, `.10` for the simulated host and `.99` for the isolation
probe's on-link address. `kind_check` then polls the appliance's IMET and the on-prem hosts'
MAC/IP Type-2 on every frr-k8s node and each pod's Type-2 at the appliance, and requires
zero-loss ICMP both ways and a UDP nonce echo per VNI.
`deploy_day2_add` adds a CUDN/stretch after isolation; `kind_day2_add` checks control-plane convergence.
`deploy_day2_remove` records route identities beside the kubeconfig, deletes the CUDN and restores inventory stretches;
`kind_day2_remove` reads those identities and checks route withdrawal. The four-playbook cycle runs twice to catch stale state on re-creation.
`kind_recheck` then checks the original stretches' pod MAC-only Type-2 routes with exact RT/VNI
at the appliance and every frr-k8s node, followed by the L2 probes. The initial `kind_check` still checks MAC/IP.
`setup-cluster.sh` pins every upstream image by digest and loads each into the nodes.
