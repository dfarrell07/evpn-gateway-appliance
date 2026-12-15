# network.evpn_gateway_test

Test-only companion collection for the EVPN Gateway Appliance e2e lane
([`test/e2e/`](../e2e/README.md)). **Not published** — it is built and installed into
the e2e execution environment next to `network.evpn_gateway` so the lane can stand
up a simulated on-prem side and AWS VPN endpoint and verify the fabric.

It exists so the production collection's contract stays clean: the appliance role
takes a real `evpn_trunk_interface`, and everything that only makes sense in the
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
| `evpn_onprem_appliance_sim` | Simulate the on-prem customer side the appliance attaches to: a VLAN trunk bridge, per-stretch VLAN sub-interfaces, and a network namespace per stretch acting as an on-prem host. `tasks/health_check.yml` asserts those hosts can reach the cloud gateway and, for IPsec, that the appliance drops the non-VPC test prefix and advertises only `evpn_bgp_ip/32` (AC3); `tasks/teardown_state.yml` checks that the appliance's teardown leaves none of its configuration, and `tasks/teardown_check.yml` checks its IPsec removal. |
| `evpn_cloud_workload` | Standalone workload VTEP for the emulated scenario. |
| `evpn_aws_vpn_sim` | IPsec scenario only: two Libreswan responder connections per appliance VPN on the TGW plus FRR ASN 64512 advertising the VPC CIDRs plus the non-VPC test prefix 192.0.2.0/24 and installing the learned on-prem route. Uses the node image's FRR service. |
| `evpn_kind_workload` | Kind-scenario workload fixtures: `tasks/cudn.yml` applies the primary CUDN and route advertisements as post-deploy test fixtures; `tasks/create_pod.yml` applies the agnhost pod on the primary CUDN and extracts its stretched address and MAC; `tasks/delete_pod.yml` removes it and waits for the deletion. |
| `evpn_tests` | Kind-scenario assertions: `tasks/evpn_onprem_l2_reachability.yml` checks the appliance learned the pod's type-2 route and reaches its stretched address. |

The [offline VPN check](../vpn/run.py) exercises `evpn_aws_infra` with the pair's tunnel fixtures.
It checks provisioning retries, both tunnels' settings, refusal before writes with one or both VPNs,
per-appliance handoff, the wait for every tunnel to be UP, attachment waits, teardown errors and
reprovisioning. Key redaction checks cover every run at `-v`. The fake checks each request and response
against botocore's EC2 model. The check runs on the controller, so a host run (`USE_IMAGE=0`) needs boto3, awscli and the
`amazon.aws` collection; without them it exits with a message saying which.

## Playbooks

| Playbook | When | What |
| --- | --- | --- |
| `network.evpn_gateway_test.simulate` | before `network.evpn_gateway.deploy` | build the simulated on-prem environment; for IPsec, add the TGW in memory and configure the AWS VPN endpoint there |
| `network.evpn_gateway_test.deploy_workload` | before `network.evpn_gateway.deploy` | deploy the standalone workload VTEP |
| `network.evpn_gateway_test.health_check` | after the deploy | simulated-host data-plane checks; with a standalone VTEP in cloud_workload, also its workload-side checks |
| `network.evpn_gateway_test.monitoring` | after `health_check` | check that turning frr-metrics off masks it, that it recovers after an FRR crash with FRR's SELinux label, loopback-only exporters, an Established BGP session, received prefixes, the series the FRR alerts read, and that every served `frrk8s_` family is in `monitoring/frrk8s-metrics.txt` |
| `network.evpn_gateway_test.evpn_cudn_fixture` | after the deploy (kind scenario) | apply the primary CUDN and route advertisements as test fixtures (the inputs for the checks the kind scenario's deploy leaves to the role defaults) |
| `network.evpn_gateway.health_check` | after the fixtures (kind scenario); after the deploy (emulated, multihoming and ipsec scenarios) | standalone validation; the scenario inventories set `evpn_health_check_workload: true`, so it also asserts the workload BGP sessions, EVPN prefixes and per-VNI remote VTEPs |
| `network.evpn_gateway_test.kind_health_check` | in place of `network.evpn_gateway.health_check` (kind scenario) | run that standalone validation, then record the result `peer-discovery-health` that the scenario requires, because the product playbook reports no result |
| `network.evpn_gateway_test.live_alerts` | after `monitoring` (emulated) | capture and replay appliance scrapes with the relay session healthy, shut down, and restored. `entrypoint_e2e.sh` uses promtool to check that only `EGABgpSessionDown` fires during shutdown and that it resolves after restoration. Synthetic samples also check firing and resolution for `EGAFrrMetricsDown` and `EGAFrrMetricsGatherErrors`. The runner records `EGA_RESULT=live-alerts` after promtool passes |
| `network.evpn_gateway_test.reload_stress` | after the deploy (`reload-stress` scenario) | on each appliance, alternate `frr-reload` between the teardown baseline and the deployed configuration (`playbooks/files/reload_stress.py`), failing on a failed reload or an FRR daemon restart and reporting FRR's crash logs; ends on the deployed configuration, also when it fails |
| `network.evpn_gateway_test.evpn_l2_reachability` | after the strict health check (kind scenario) | apply a pod on the primary CUDN and assert the appliance learned its type-2 route and reaches its stretched address (ICMP + HTTP) |
| `network.evpn_gateway_test.teardown` | on cleanup (non-clab runs) | remove the simulated on-prem environment and the standalone VTEP |
| `network.evpn_gateway_test.multihoming` | after `network.evpn_gateway.deploy` | verify LACP, BFD, EVPN routes and failover across appliance, access-link, and relay outages with a kind workload |
