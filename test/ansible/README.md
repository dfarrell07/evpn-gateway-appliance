# network.evpn_gateway_test

Test-only companion collection for the EVPN Gateway Appliance e2e lane
([`test/e2e/`](../README.md)). **Not published** — it is built and installed into
the e2e execution environment next to `network.evpn_gateway` so the lane can stand
up a simulated on-prem side and verify it.

It exists so the production collection's contract stays clean: the appliance role
takes a real `trunk_interface`, and everything that only makes sense in the
emulated fabric (fabricating a trunk and fake on-prem hosts, pinging from them)
lives here instead.

## Simulation workload

Production `deploy.yml` discovers OCP frr-k8s pods into `cloud_workload`
when the group is empty. This collection carries the simulation path: the
emulated scenario lists a standalone VTEP in `cloud_workload`, runs
`network.evpn_gateway_test.deploy_workload`, then `network.evpn_gateway.deploy`
(the non-empty group keeps discovery out of the way).

## Roles

| Role | Purpose |
| --- | --- |
| `evpn_onprem_appliance_sim` | Simulate the on-prem customer side the appliance attaches to: a VLAN trunk bridge, per-stretch VLAN sub-interfaces, and a network namespace per stretch acting as an on-prem host. `tasks/healthcheck.yml` asserts those hosts can reach the cloud gateway; `tasks/isolation.yml` asserts no stretch reaches another, routed or at L2. |
| `evpn_cloud_workload` | Standalone workload VTEP for the emulated scenario. |
| `evpn_kind_routes` | Named pod discovery and specific Type-2/3 FRR JSON checks for every kind VNI. |
| `evpn_kind_l2` | Zero-loss ICMP both ways and a UDP nonce echo per VNI after convergence. |
| `evpn_kind_vni` | Per-VNI RTs, pod/host MAC separation and day-2 stretch addition/removal through the collection deploy (control plane only). |

## Playbooks

| Playbook | When | What |
| --- | --- | --- |
| `network.evpn_gateway_test.simulate` | before `network.evpn_gateway.deploy` | build the simulated on-prem environment |
| `network.evpn_gateway_test.deploy_workload` | before `network.evpn_gateway.deploy` | deploy the standalone workload VTEP |
| `network.evpn_gateway_test.healthcheck` | after the deploy | simulated-host data-plane checks; with a standalone VTEP in cloud_workload, also its workload-side checks |
| `network.evpn_gateway_test.monitoring` | after `healthcheck` | check that turning frr-metrics off masks it, that it recovers after an FRR crash with FRR's SELinux label, loopback binding, an Established BGP session, received prefixes and that every served `frrk8s_` family is in `monitoring/frrk8s-metrics.txt` |
| `network.evpn_gateway_test.kind_check` | after the kind deploy | CORENET-7508 points 3 and 4, then per-VNI RT/MAC checks |
| `network.evpn_gateway_test.isolation` | after the deploy | stretch isolation probes between the simulated hosts; needs two stretches |
| `network.evpn_gateway_test.deploy_day2_add` | after isolation | add the day-2 CUDN/stretch through the product deploy |
| `network.evpn_gateway_test.kind_day2_add` | after deploy_day2_add | check day-2 convergence and run the product health checks |
| `network.evpn_gateway_test.deploy_day2_remove` | after kind_day2_add | record route identities beside the kubeconfig, delete the CUDN and restore inventory stretches |
| `network.evpn_gateway_test.kind_day2_remove` | after deploy_day2_remove | read the recorded identities and check withdrawal and the restored VNIs |
| `network.evpn_gateway_test.kind_recheck` | after both day-2 add/remove cycles | re-check the original stretches' pod MAC-only Type-2 routes (exact RT/VNI at every speaker) and L2 probes |
| `network.evpn_gateway_test.teardown` | on cleanup (non-clab runs) | remove the simulated on-prem environment and the standalone VTEP |
| `network.evpn_gateway_test.multihoming` | after `network.evpn_gateway.deploy` | verify LACP, BFD, peer Ethernet Segment routes, DF election, overlay failover and FRR restart |
