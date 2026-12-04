# evpn_kind_vni

Check per-VNI RTs and MAC separation on all kind speakers. After isolation,
`kind_day2_add` adds a stretch through the collection deploy; `kind_day2_remove`
proves route presence, deletes its CUDN, redeploys the original stretches and
checks IMET/Type-2 withdrawal and kernel VNI restoration. Day-2 covers only the
control plane: the topology has no on-prem host on the new VLAN.
