# evpn_kind_routes

Check CORENET-7508 point 3 on the existing kind fabric. Requires nonempty
`onprem_appliances` and `cloud_infra` groups, three kind nodes with frr-k8s,
`stretches` and one `kind_probes` entry per stretch (`stretch`, `cudn`,
`namespace`, `pod`). Reads each named pod's primary network annotation and
checks the CUDN subnet/VNI against its stretch.

For every VNI and appliance, poll FRR JSON for the appliance IMET with its
VTEP as originator on each frr-k8s node, the pod MAC/IP Type-2 at the appliance,
and the simulated host MAC/IP Type-2 on each frr-k8s node after stimulating ARP.
Queries select a specific VNI and originator or MAC/IP; only valid paths pass.
Polls allow 30 retries at two-second intervals and print the last result on
failure. Kubernetes queries use `kubernetes.core` with the controller's `KUBECONFIG`;
appliance commands use Ansible SSH with privilege escalation.

Run through `network.evpn_gateway_test.kind_check` after deploy. The following
`evpn_kind_l2` role uses the discovered `_evpn_kind_routes_probes` facts in that same play.
