# evpn_monitoring_check

Check the frr-metrics switch, FRR crash recovery, BGP sessions and received prefixes,
SELinux confinement, loopback binding and served metric families. On `onprem_appliances`,
require a non-empty `stretches` list, L2 VNI info at 1 and remote VTEPs >= 1 for every stretch (`10000 + vlan`),
within 36 retries at 5 seconds; report missing VNIs if convergence fails.
Kind sets `evpn_monitoring_check_workload: false` to skip `cloud_workload` hosts;
its workload VTEPs run in frr-k8s pods, so only the appliance and relay are checked.
