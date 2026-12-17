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
| `evpn_onprem_appliance_sim` | Simulate the on-prem customer side the appliance attaches to: a VLAN trunk bridge, per-stretch VLAN sub-interfaces, and a network namespace per stretch acting as an on-prem host. `tasks/health_check.yml` asserts those hosts can reach the cloud gateway and, for IPsec, that the appliance drops the non-VPC test prefix and advertises only `tunnel.network_cidr` (AC3); `tasks/frame_budget.yml` pings at the workload MTU budget with DF set and requires that no appliance, relay or workload VTEP fragments or reassembles a packet meanwhile; the teardown playbook checks the appliance and relay on every transport via `tasks/teardown_state.yml`, and checks appliance IPsec removal via `tasks/teardown_check.yml`. |
| `evpn_cloud_workload` | Standalone workload VTEP for the emulated scenario. `tasks/foreign_rt.yml` runs from the appliance play in `emulated_dataplane`: it changes the workload VTEP's export route target and requires that the appliance does not import the route. |
| `evpn_aws_vpn_sim` | IPsec scenario only: two Libreswan responder connections per appliance VPN on the TGW plus FRR ASN 64512 advertising the VPC CIDRs plus the non-VPC test prefix 192.0.2.0/24 and installing the learned on-prem route. Uses the node image's FRR service. |
| `evpn_kind_workload` | Kind-scenario workload fixtures: `tasks/cudn.yml` applies the primary CUDN and route advertisements as post-deploy test fixtures; `tasks/create_pod.yml` applies the agnhost pod of a stretch (`l2_stretch`, named in `kind_workloads`) on the primary CUDN and records its stretched address and MAC; `tasks/delete_pod.yml` removes it and waits for the deletion. |
| `evpn_tests` | In kind, `tasks/evpn_onprem_l2_reachability.yml` checks the pod's and the simulated host's type-2 routes and, through `tasks/evpn_l2_fdb.yml`, their VXLAN FDB entries on both sides (before and after the traffic, none kernel-learned), then ping, HTTP and UDP between them in both directions (the simulated host's responder is `playbooks/files/l2_responder.py`), and, through `tasks/evpn_l2_large_packets.yml`, DF packets from the pod at the path budget. In emulated, `tasks/reset_peer.yml`, `tasks/prefix_limit.yml` and `tasks/withdraw_host.yml` check relay session recovery, the EVPN prefix limit and host withdrawal; `tasks/mobility.yml` moves a pod and fails on any loss or duplicate, as `playbooks/files/ping_check.py` does for a host or namespace. `tasks/ping_sample_start.yml` and `tasks/ping_sample_check.yml` count numbered echoes through a fault. `tasks/arp_suppression.yml` (emulated) checks, on every stretch, that the appliance answers ARP for a workload endpoint without it crossing VXLAN, and that it crosses once the binding is withdrawn. `tasks/health_fault.yml` (emulated) injects one fault and requires the product health check to catch it. `tasks/frr_restart_loss.yml` restarts FRR on one node under numbered echoes. `tasks/evpn_broadcast_isolation.yml` checks that each host's and pod's broadcast stays on its own VNI; `tasks/wireguard_state.yml` reads the hashes and unit invocation of a host's WireGuard state (the appliance's and the relay's). |

## Playbooks

| Playbook | When | What |
| --- | --- | --- |
| `network.evpn_gateway_test.simulate` | before `network.evpn_gateway.deploy` | build the simulated on-prem environment; for IPsec, add the TGW in memory and configure the AWS VPN endpoint there |
| `network.evpn_gateway_test.deploy_workload` | before `network.evpn_gateway.deploy` | deploy the standalone workload VTEP |
| `network.evpn_gateway_test.health_check` | after the deploy | simulated-host data-plane checks; with a standalone VTEP in cloud_workload, also its workload-side checks |
| `network.evpn_gateway_test.emulated_dataplane` | after `health_check` in `emulated` | count unicast and broadcast per workload VNI, check which trunk frames enter VXLAN, and change a workload export RT to verify appliance import and kernel flood membership |
| `network.evpn_gateway_test.evpn_routes` | imported by `health_check`; run on its own in `kind` | require each stretch's Type-3 VTEPs, installed as remote VTEPs, and Type-2 gateway bindings with the originator's route target, next hop and AS path through the relay |
| `network.evpn_gateway_test.arp_suppression` | after `health_check` (emulated scenario) | check, on every stretch, that ARP from a simulated host for a workload endpoint is answered with no request reaching the standalone VTEP, and crosses VXLAN after the endpoint's MAC/IP is withdrawn |
| `network.evpn_gateway_test.monitoring` | after `health_check` | check that turning frr-metrics off masks it, that it recovers after an FRR crash with FRR's SELinux label, loopback binding, an Established BGP session, received prefixes and that every served `frrk8s_` family is in `monitoring/frrk8s-metrics.txt` |
| `network.evpn_gateway_test.evpn_cudn_fixture` | after the deploy (kind scenario) | apply the primary CUDN and route advertisements as test fixtures (the inputs for the checks the kind scenario's deploy leaves to the role defaults) |
| `network.evpn_gateway.health_check` | after the fixtures (kind scenario); after the deploy (emulated, multihoming and ipsec scenarios) | standalone validation; the scenario inventories set `evpn_health_check_workload: true`, so it also asserts the workload BGP sessions, EVPN prefixes and per-VNI remote VTEPs |
| `network.evpn_gateway_test.kind_health_check` | in place of `network.evpn_gateway.health_check` (kind scenario) | run that standalone validation, then record the result `peer-discovery-health` that the scenario requires, because the product playbook reports no result |
| `network.evpn_gateway_test.health_faults` | after `monitoring` in `emulated` | Add a VXLAN device on the relay, stop FRR on the appliance and shut the appliance's neighbor on the relay, one at a time. The product health check playbook must fail for that reason, then pass after recovery. |
| `network.evpn_gateway_test.frr_restart_loss` | after `emulated_faults` | restart FRR on the appliance and then the relay under numbered echoes between the workload VTEP and a simulated on-prem host, both ways: the loss may span at most 20 s from the first lost echo and forwarding must be back within 10 s of the restart returning; reports `EGA_RESULT=frr-restart-loss` |
| `network.evpn_gateway_test.emulated_faults` | after monitoring in `emulated` | Require the deployed EVPN prefix limit on both relay sessions. Reset each relay neighbor and verify both address families, remote routes and numbered stretch echoes sent through the reset (one run of lost echoes within 120 s, which includes the test's own wait to see the session down, none duplicated, the last answered, and forwarding back within 20 s of the neighbor being re-enabled, which includes the session coming back and its routes). Exceed the relay's EVPN limit for the on-prem peer and check the FRR reason, session isolation and recovery. Disconnect a simulated host and flush its neighbor and MAC on the appliance by hand (the disconnect only gates on carrier, and nothing waits for ageing), checking that its Type-2 route, remote FDB and kernel neighbor leave the workload VTEP while its flood entry stays, then restore it and check they return. Traffic after the prefix-limit and host faults is checked once after recovery, not through the fault. Move its MAC/IP five times and check the mobility sequence, forwarding and duplicate detection. |
| `network.evpn_gateway_test.evpn_l2_reachability` | after the strict health check (kind scenario) | apply a pod on the primary CUDN, check its and the simulated host's type-2 routes and FDB entries, zero-loss ping, HTTP and UDP between them both ways, then DF packets from the pod at the path budget |
| `network.evpn_gateway_test.ipsec_rerun` | after `health_check` (ipsec scenario) | rerun the unchanged deploy under running pings: no tunnel replaced, no ping lost |
| `network.evpn_gateway_test.ipsec_restart` | after `ipsec_rerun` (ipsec scenario) | restart IPsec on one appliance at a time: new Child SAs, both AWS BGP sessions and pings delivering again once the appliance is back in its Ethernet Segment (waited for up to 180 s for a Child SA on both AWS connections, then up to 225 s for the segment), with the last 10 s of echoes all answered; it bounds recovery, not the loss |
| `network.evpn_gateway_test.kind_day2` | after the first deploy (kind scenario) | add a staging stretch (VLAN 200) to the staged inventory, the simulated on-prem side and a new primary CUDN; the harness then reruns `network.evpn_gateway.deploy` |
| `network.evpn_gateway_test.kind_day2_verify` | after the day-2 deploy | compare the WireGuard state of the appliance (the relay's private key only, because its config lists the stretches) with the one `kind_day2` kept, repeat the reachability checks on a pod on the staging stretch and check that broadcasts stay on their own stretch (the route checks are `evpn_routes`', which runs right before it) |
| `network.evpn_gateway_test.teardown` | on cleanup (non-clab runs) | remove the simulated on-prem environment and the standalone VTEP |
| `network.evpn_gateway_test.multihoming` | after `network.evpn_gateway.deploy` | verify LACP, BFD, EVPN routes and failover across appliance, access-link, and relay outages with a kind workload |
