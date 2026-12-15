# network.evpn_gateway_test

Test-only companion collection for the EVPN Gateway Appliance e2e lane
([`test/e2e/`](../e2e/README.md)). **Not published** — it is built and installed into
the e2e execution environment next to `network.evpn_gateway` so the lane can stand
up a simulated on-prem side and AWS VPN endpoint and verify the fabric.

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
| `evpn_onprem_appliance_sim` | Simulate the on-prem customer side the appliance attaches to: a VLAN trunk bridge, per-stretch VLAN sub-interfaces, and a network namespace per stretch acting as an on-prem host. `tasks/health_check.yml` asserts those hosts can reach the cloud gateway and, for IPsec, that the appliance drops the non-VPC test prefix and advertises only `tunnel.network_cidr` (AC3); `tasks/teardown_check.yml` checks what the appliance's teardown leaves. |
| `evpn_cloud_workload` | Standalone workload VTEP for the emulated scenario. |
| `evpn_aws_vpn_sim` | IPsec scenario only: two Libreswan responder connections per appliance VPN on the TGW plus FRR ASN 64512 advertising the VPC CIDRs plus the non-VPC test prefix 192.0.2.0/24 and installing the learned on-prem route. Uses the node image's FRR service. |
| `evpn_kind_workload` | Kind-scenario workload fixtures: `tasks/create_pod.yml` applies the agnhost pod on the primary CUDN and extracts its stretched address and MAC; `tasks/delete_pod.yml` removes it and waits for the deletion; `tasks/restore_cudn.yml` leaves a CUDN present again from the caller's copy of its definition. |
| `evpn_tests` | Kind-scenario assertions: `tasks/evpn_onprem_l2_reachability.yml` checks the pod's and the simulated host's type-2 routes and, through `tasks/evpn_l2_fdb.yml`, their VXLAN FDB entries on both sides (before and after the traffic, none kernel-learned), then ping, HTTP and UDP between them in both directions (the simulated host's responder is `playbooks/files/l2_responder.py`), and, through `tasks/evpn_l2_large_packets.yml`, DF packets from the pod at the path budget. `tasks/ping_pod.yml` pings from a pod and fails on any loss or duplicate, as `playbooks/files/ping_check.py` does for a host or namespace. `tasks/ping_sample_start.yml` and `tasks/ping_sample_check.yml` count numbered echoes through a fault. `tasks/evpn_appliance_vteps.yml` checks which workload VTEPs the appliance's Type-3 routes and flood list hold; `tasks/evpn_broadcast_isolation.yml` checks that each host's and pod's broadcast stays on its own VNI; `tasks/evpn_frr_crash.yml` kills a host's FRR and waits for the new sessions; `tasks/wireguard_state.yml` reads the hashes and unit invocation of the appliance's WireGuard state. `tasks/frr_restart_loss.yml` restarts FRR on one node under them. |

## Playbooks

| Playbook | When | What |
| --- | --- | --- |
| `network.evpn_gateway_test.simulate` | before `network.evpn_gateway.deploy` | build the simulated on-prem environment; for IPsec, add the TGW in memory and configure the AWS VPN endpoint there |
| `network.evpn_gateway_test.deploy_workload` | before `network.evpn_gateway.deploy` | deploy the standalone workload VTEP |
| `network.evpn_gateway_test.health_check` | after the deploy | simulated-host data-plane checks; with a standalone VTEP in cloud_workload, also its workload-side checks |
| `network.evpn_gateway_test.evpn_routes` | imported by `health_check`; run on its own in `kind` | require each stretch's Type-3 VTEPs, installed as remote VTEPs, and Type-2 gateway bindings with the originator's route target, next hop and AS path through the relay |
| `network.evpn_gateway_test.monitoring` | after `health_check` | check that turning frr-metrics off masks it, that it recovers after an FRR crash with FRR's SELinux label, loopback binding, an Established BGP session, received prefixes and that every served `frrk8s_` family is in `monitoring/frrk8s-metrics.txt` |
| `network.evpn_gateway_test.frr_restart_loss` | after `monitoring` | restart FRR on the appliance and then the relay under numbered echoes between the workload VTEP and a simulated on-prem host, both ways: the loss may span at most 20 s from the first lost echo, forwarding must be back within 10 s of BGP being Established again and nothing may be lost in the 60 s after that; reports `EGA_RESULT=frr-restart-loss` |
| `network.evpn_gateway_test.evpn_l2_reachability` | after the deploy (kind scenario) | apply a pod on the primary CUDN, check its and the simulated host's type-2 routes and FDB entries, zero-loss ping, HTTP and UDP between them both ways, then DF packets from the pod at the path budget |
| `network.evpn_gateway_test.kind_day2` | after the first deploy (kind scenario) | add a staging stretch (VLAN 200) to the staged inventory, the simulated on-prem side and a new primary CUDN; the harness then reruns `network.evpn_gateway.deploy` |
| `network.evpn_gateway_test.kind_day2_verify` | after the day-2 deploy | compare the WireGuard state with the one `kind_day2` kept, repeat the reachability checks on a pod per stretch and check that broadcasts stay on their own stretch (the route checks are `evpn_routes`', which runs right before it) |
| `network.evpn_gateway_test.kind_cudn_lifecycle` | after `kind_day2_verify` | delete the production CUDN, require the appliance to forget its workload VTEPs and keep staging's, recreate it from the definition the cluster held, with numbered pings from staging's simulated host to a staging pod that may lose none; the harness then runs `evpn_routes` |
| `network.evpn_gateway_test.kind_restarts` | after `kind_cudn_lifecycle` and `evpn_routes`, last | check both stretches, then kill FRR on the appliance and then on the relay; after each crash, require fresh (not stale) host and pod Type-2 routes on both stretches and zero-loss traffic both ways with no scripted ARP or warm-up packet |
| `network.evpn_gateway_test.teardown` | on cleanup (non-clab runs) | remove the simulated on-prem environment and the standalone VTEP |
| `network.evpn_gateway_test.multihoming` | after `network.evpn_gateway.deploy` | verify LACP, BFD, peer Ethernet Segment routes, DF election, overlay failover and FRR restart |
