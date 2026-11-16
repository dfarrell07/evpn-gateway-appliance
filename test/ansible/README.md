# network.evpn_gateway_test

Test-only companion collection for the EVPN Gateway Appliance e2e lane
([`test/e2e/`](../e2e/README.md)). **Not published** — it is built and installed into
the e2e execution environment next to `network.evpn_gateway` so the lane can stand
up a simulated on-prem side and AWS VPN endpoint and verify the fabric.

It exists so the production collection's contract stays clean: the appliance role
takes a real `trunk_interface`, and everything that only makes sense in the
emulated fabric (fabricating a trunk and fake on-prem hosts, pinging from them)
lives here instead.

## Roles

| Role | Purpose |
| --- | --- |
| `evpn_onprem_appliance_sim` | Simulate the on-prem customer side the appliance attaches to: a VLAN trunk bridge, per-stretch VLAN sub-interfaces, and a network namespace per stretch acting as an on-prem host. `tasks/healthcheck.yml` asserts those hosts can reach the cloud gateway. |
| [`evpn_aws_vpn_sim`](roles/evpn_aws_vpn_sim/README.md) | IPsec scenario only: two Libreswan responders on the TGW plus FRR ASN 64512 advertising the VPC CIDRs and installing the learned on-prem route. Uses the node image's embedded FRR service. |

## Playbooks

| Playbook | When | What |
| --- | --- | --- |
| `network.evpn_gateway_test.simulate` | before `network.evpn_gateway.deploy` | build the simulated on-prem environment; for IPsec, add the TGW in memory and configure the AWS VPN endpoint there |
| `network.evpn_gateway_test.healthcheck` | after the deploy | run the simulated-host data-plane checks |
| `network.evpn_gateway_test.teardown` | on cleanup (non-clab runs) | remove the simulated on-prem environment |

Transport selection and single-scenario commands are documented in
[`Transport scenarios`](../e2e/README.md#transport-scenarios). For example,
`EGA_E2E_SCENARIOS=ipsec test/e2e/run_e2e.sh` selects IPsec with the usual
remote-runner SSH/image environment. Extra-vars come from
`test/e2e/inventory/scenarios/ipsec.yml`, including public TEST-ONLY PSKs and
`evpn_aws_infra_vpn_check_telemetry: false`. The WireGuard scenario has no overrides.

The TGW is added with `ansible.builtin.add_host` only during `simulate.yml`;
the unchanged inventory used by subsequent product deploy/health playbooks
does not contain it. Containerlab removes the VPN simulator with its node;
the non-clab `teardown` playbook still covers only the on-prem simulation.

The emulator does not prove AWS telemetry, real NAT-T, AWS rekey/maintenance
behavior, ECMP, or route limits. A live rootful topology run is needed to check
SAs, route installation, EVPN convergence, and traffic. Real AWS qualification
remains separate.
