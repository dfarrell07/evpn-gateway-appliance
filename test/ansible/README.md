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
| `evpn_onprem_appliance_sim` | Simulate the on-prem customer side the appliance attaches to: a VLAN trunk bridge, per-stretch VLAN sub-interfaces, and a network namespace per stretch acting as an on-prem host. `tasks/healthcheck.yml` asserts those hosts can reach the cloud gateway and, for IPsec, that the appliance drops the non-VPC test prefix and advertises only `tunnel.network_cidr` (AC3). The health and teardown checks require each VPC's lookup and blackhole rules to exist after deploy and disappear after teardown. |
| `evpn_cloud_workload` | Standalone workload VTEP for the emulated scenario. |
| `evpn_aws_vpn_sim` | IPsec scenario only: two Libreswan responder connections per appliance VPN on the TGW plus FRR ASN 64512 advertising the VPC CIDRs plus the non-VPC test prefix 192.0.2.0/24 and installing the learned on-prem route. Uses the node image's FRR service. |
| `evpn_kind_workload` | Kind-scenario workload fixtures: `tasks/create_pod.yml` applies the agnhost pod on the primary CUDN and extracts its stretched address and MAC; `tasks/delete_pod.yml` removes it and waits for the deletion. |
| `evpn_tests` | Kind-scenario assertions: `tasks/evpn_onprem_l2_reachability.yml` checks the appliance learned the pod's type-2 route and reaches its stretched address. `tasks/ping_pod.yml` pings from a pod and fails on any loss or duplicate, as `playbooks/files/ping_check.py` does for a host or namespace. `tasks/ping_sample_start.yml` and `tasks/ping_sample_check.yml` count numbered echoes through a fault. |

## Playbooks

| Playbook | When | What |
| --- | --- | --- |
| `network.evpn_gateway_test.simulate` | before `network.evpn_gateway.deploy` | build the simulated on-prem environment; for IPsec, add the TGW in memory and configure the AWS VPN endpoint there |
| `network.evpn_gateway_test.deploy_workload` | before `network.evpn_gateway.deploy` | deploy the standalone workload VTEP |
| `network.evpn_gateway_test.healthcheck` | after the deploy | simulated-host and standalone VTEP checks |
| `network.evpn_gateway_test.ipsec_faults` | after `healthcheck` (ipsec scenario) | tunnel loss and recovery, then the product health check and the EVPN routes (`test/e2e/README.md` lists the assertions) |
| `network.evpn_gateway_test.evpn_routes` | imported by `healthcheck`; run on its own in `kind` | require each stretch's Type-3 VTEPs, installed as remote VTEPs, and Type-2 gateway bindings with the originator's route target, next hop and AS path through the relay |
| `network.evpn_gateway_test.dx_faults` | after DX preflight | verify the 1550-byte DF threshold, the blackhole on carrier loss, recovery after carrier returns and the product health check (`test/e2e/README.md` lists the assertions) |
| `network.evpn_gateway_test.monitoring` | after `healthcheck` | check that turning frr-metrics off masks it, that it recovers after an FRR crash with FRR's SELinux label, loopback binding, an Established BGP session, received prefixes and that every served `frrk8s_` family is in `monitoring/frrk8s-metrics.txt` |
| `network.evpn_gateway_test.evpn_l2_reachability` | after the deploy (kind scenario) | apply a pod on the primary CUDN and assert the appliance learned its type-2 route and reaches its stretched address (ICMP + HTTP) |
| `network.evpn_gateway_test.teardown` | on cleanup (non-clab runs) | remove the simulated on-prem environment and the standalone VTEP |
| `network.evpn_gateway_test.multihoming` | after `network.evpn_gateway.deploy` | verify LACP, BFD, peer Ethernet Segment routes, DF election, overlay failover and FRR restart |
| `network.evpn_gateway_test.teardown_check` | after `network.evpn_gateway.teardown` (dx and ipsec scenarios) | no FRR static routes remain on the appliance and, in dx, both VPCs' policy rules are gone |
