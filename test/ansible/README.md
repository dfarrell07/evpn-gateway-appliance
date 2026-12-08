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
multihoming scenario lists a standalone VTEP in `cloud_workload`, runs
`network.evpn_gateway_test.deploy_workload`, then `network.evpn_gateway.deploy`
(the non-empty group keeps discovery out of the way).

## Roles

| Role | Purpose |
| --- | --- |
| `evpn_onprem_appliance_sim` | Simulate the on-prem customer side the appliance attaches to: a VLAN trunk bridge, per-stretch VLAN sub-interfaces, and a network namespace per stretch acting as an on-prem host. `tasks/healthcheck.yml` asserts those hosts can reach the cloud gateway. |
| `evpn_cloud_workload` | Standalone workload VTEP for multihoming. |

## Playbooks

| Playbook | When | What |
| --- | --- | --- |
| `network.evpn_gateway_test.simulate` | before `network.evpn_gateway.deploy` | build the simulated on-prem environment |
| `network.evpn_gateway_test.deploy_workload` | before `network.evpn_gateway.deploy` | deploy the standalone workload VTEP |
| `network.evpn_gateway_test.healthcheck` | after a standalone VTEP deploy | check the workload's relay session and remote VTEPs, plus per-stretch pings between gateways and from the simulated hosts |
| `network.evpn_gateway_test.l2_pod` | after the deploy (kind scenario) | check the pod VNI's remote VTEP and both Type-2 routes, then verify zero-loss ping and HTTP identity from appliance to pod and between host and pod in both directions |
| `network.evpn_gateway_test.kind_day2` | after `l2_pod` (kind scenario) | add the VLAN 200 simulated host, CUDN and inventory entry; the harness then reruns `deploy` |
| `network.evpn_gateway_test.kind_day2_verify` | after that rerun (kind scenario) | create staging's pod, reuse production's existing pod, and check per-VNI route targets, selected Type-2 MAC/IP paths, gateway advertisement, VTEPs, scoped FDB membership, and that each pod's broadcast reaches only its own on-prem host |
| `network.evpn_gateway_test.monitoring` | after `kind_day2_verify` (kind scenario) | toggle frr-metrics and kill FRR on the appliance, then the relay. Check exporter recovery, SELinux label, loopback binding, metric families, expected peers and production VNI. After each kill, verify every kind node has a speaker and relay sessions recover. Check the host and pod Type-2 routes before probing traffic on each stretch |
| `network.evpn_gateway_test.teardown` | on cleanup (non-clab runs) | remove the simulated on-prem environment and the standalone VTEP |
| `network.evpn_gateway_test.multihoming` | after `network.evpn_gateway.deploy` | verify LACP, BFD, peer Ethernet Segment routes, DF election, overlay failover and FRR restart |
