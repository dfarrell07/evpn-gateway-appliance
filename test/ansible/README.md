# network.evpn_gateway_test

Test-only companion collection for the EVPN Gateway Appliance e2e lane
([`test/e2e/`](../e2e/README.md)). **Not published** — it is built and installed into
the e2e execution environment next to `network.evpn_gateway` so the lane can stand
up a simulated on-prem side and AWS VPN endpoint and verify the fabric.

It exists so the production collection's contract stays clean: the appliance role
takes a real `trunk_interface`, and everything that only makes sense in the
emulated fabric (fabricating a trunk and fake on-prem hosts, pinging from them)
lives here instead.

## FRR on stock EL10 test hosts

Provisioning creates stock EL10 hosts, which lack the appliance's FRR service. Until an
appliance AMI boots on EC2, run this fixture after `provision-aws.yml` writes the inventory
and before `deploy.yml`. Check the generated inventory first: with no on-prem appliance
listed, provisioning lists the controller as one.

```bash
cd ansible
ansible-playbook -i inventory/hosts.yml ../test/ansible/playbooks/install_frr_fixture.yml
ansible-playbook -i inventory/hosts.yml playbooks/deploy.yml
```

The fixture targets `cloud_infra` (`-e frr_fixture_hosts=PATTERN` for others) and refuses
hosts that are not stock EL10, including bootc appliances. It installs the appliance's
payload loader and FRR unit with the FRR image pinned in the
[appliance Containerfile](../../image/rhel10/Containerfile), or `FRR_IMAGE` if set to
another digest-pinned reference. The controller pulls the image with Skopeo and `flock`,
using `REGISTRY_AUTH_FILE` or its default registry login, and caches it under
`${XDG_CACHE_HOME:-~/.cache}/evpn-frr-fixture`; credentials never reach the hosts.
The deploy role then seeds `/etc/frr` and starts FRR.

## Simulation workload

Production `deploy.yml` discovers OCP frr-k8s pods into `cloud_workload`
when the group is empty. This collection carries the simulation path: the
emulated scenario lists a standalone VTEP in `cloud_workload`, runs
`network.evpn_gateway_test.deploy_workload`, then `network.evpn_gateway.deploy`
(the non-empty group keeps discovery out of the way).

## Roles

| Role | Purpose |
| --- | --- |
| `evpn_onprem_appliance_sim` | Simulate the on-prem customer side the appliance attaches to: a VLAN trunk bridge, per-stretch VLAN sub-interfaces, and a network namespace per stretch acting as an on-prem host. `tasks/healthcheck.yml` asserts those hosts can reach the cloud gateway and, for IPsec, that the appliance drops the non-VPC test prefix and advertises only `tunnel.network_cidr` (AC3); `tasks/teardown_check.yml` checks what the appliance's teardown leaves. |
| `evpn_cloud_workload` | Standalone workload VTEP for the emulated scenario. |
| `evpn_aws_vpn_sim` | IPsec scenario only: two Libreswan responder connections per appliance VPN on the TGW plus FRR ASN 64512 advertising the VPC CIDRs plus the non-VPC test prefix 192.0.2.0/24 and installing the learned on-prem route. Uses the node image's FRR service. |

## Playbooks

| Playbook | When | What |
| --- | --- | --- |
| `network.evpn_gateway_test.simulate` | before `network.evpn_gateway.deploy` | build the simulated on-prem environment; for IPsec, add the TGW in memory and configure the AWS VPN endpoint there |
| `network.evpn_gateway_test.deploy_workload` | before `network.evpn_gateway.deploy` | deploy the standalone workload VTEP |
| `network.evpn_gateway_test.healthcheck` | after the deploy | simulated-host data-plane checks; with a standalone VTEP in cloud_workload, also its workload-side checks |
| `network.evpn_gateway_test.monitoring` | after `healthcheck` | check that turning frr-metrics off masks it, that it recovers after an FRR crash with FRR's SELinux label, loopback binding, an Established BGP session, received prefixes and that every served `frrk8s_` family is in `monitoring/frrk8s-metrics.txt` |
| `network.evpn_gateway_test.teardown` | on cleanup (non-clab runs) | remove the simulated on-prem environment and the standalone VTEP |
| `network.evpn_gateway_test.multihoming` | after `network.evpn_gateway.deploy` | verify LACP, BFD, peer Ethernet Segment routes, DF election, overlay failover and FRR restart |
