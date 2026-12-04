# evpn_kind_routes

Check CORENET-7508 point 3 on the existing kind fabric. Requires nonempty
`onprem_appliances` and `cloud_infra` groups, three kind nodes with frr-k8s,
`stretches` and one `kind_probes` entry per stretch (`stretch`, `cudn`,
`namespace`, `pod`). Reads each named pod's primary network annotation and
checks the CUDN subnet/VNI against its stretch.

For every VNI and appliance, poll FRR JSON for the appliance IMET with its
VTEP as originator on each frr-k8s node, the pod MAC/IP Type-2 with its exact RT and advertised VNI at every speaker,
and the simulated host MAC/IP Type-2 on each frr-k8s node after stimulating ARP.
Queries select a specific VNI and originator or MAC/IP; every valid Type-2 path must carry the expected VNI and exact RT set.
Polls allow 30 retries at two-second intervals and print the last result on
failure. Kubernetes queries use `kubernetes.core` with the controller's `KUBECONFIG`;
appliance commands use Ansible SSH with privilege escalation.

Run through `network.evpn_gateway_test.kind_check` after deploy. The following
`evpn_kind_l2` role uses the discovered `_evpn_kind_routes_probes` facts in that same play.

`evpn_kind_routes_mac_only: true` selects the pod MAC-only Type-2 query with the same
exact RT/VNI checks; the simulated-host MAC/IP checks still run. `kind_recheck` uses this
mode with `evpn_kind_l2` on the original stretches after both day-2 add/remove cycles.
