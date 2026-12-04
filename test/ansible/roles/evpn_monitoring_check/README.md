# evpn_monitoring_check

Check the frr-metrics switch, FRR crash recovery, BGP sessions and received prefixes,
SELinux confinement, loopback binding and served metric families. On `onprem_appliances`,
also require a non-empty `stretches` list, L2 VNI info at 1 and remote VTEPs >= 1 for every stretch
(`10000 + vlan`), within 36 retries at 5 seconds. The check reports missing VNIs if convergence fails.
