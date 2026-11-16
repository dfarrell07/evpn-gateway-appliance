# evpn_aws_vpn_sim

Test-only AWS VPN endpoint on the containerlab `tgw` node. Requires the appliance
node image with Libreswan 5.4 and its `frr-container.service`/embedded FRR payload.
The topology supplies the two outside addresses and VPC links. This role enables
forwarding, runs two Libreswan responders, and configures ASN 64512 to advertise
the infra/workload VPC CIDRs and install the on-prem prefix learned over BGP.

`evpn_aws_vpn_sim_ipsec` takes the same secret two-tunnel handoff as
`evpn_onprem_appliance_ipsec`; `simulate.yml` passes it directly. The scenario also
sets `evpn_aws_vpn_sim_management_ip` for SSH and the BGP router ID. Shared inputs
are `tunnel.network_cidr`, `bgp.onprem_asn`, `infra_vpc_cidr`, and `workload_vpc_cidr`.
Secret rendering uses `no_log`, no diffs, and a mode 0600 `/etc/ipsec.secrets`.
The public fixture PSKs are TEST-ONLY.

Both connections use `auto=add` so the appliance initiates. Libreswan manages
`ipsec1`/`ipsec2` and their AWS-side /30 addresses; `uniqueids=no` permits the
same CGW identity on both connections. `leftupdown=""` disables the default
updown script so it cannot try to install a `0.0.0.0/0` route; forwarding is
configured here and FRR owns the routes. See
[`ipsec.conf(5)`](https://libreswan.org/man/ipsec.conf.5.html)
(`auto`, `leftupdown`, `ipsec-interface`, and `interface-ip`; the 5.4 manual
documents the endpoint-specific spelling `leftinterface-ip`).

FRR's `no bgp network import-check` allows the /16 VPC announcements with only
the topology's /24 attachment links in the RIB. Explicit inbound/outbound
prefix lists admit only the on-prem prefix and advertise only the two VPCs;
zebra installs learned routes. One best path is used. See the
[FRR BGP manual](https://docs.frrouting.org/en/stable-10.5/bgp.html)
(`bgp network import-check`, `bgp ebgp-requires-policy`, and `maximum-paths`).

The TGW host is added in memory only to `simulate.yml`, using
[`ansible.builtin.add_host`](https://docs.ansible.com/ansible/latest/collections/ansible/builtin/add_host_module.html).
Separate product deploy/health playbook invocations do not see it. There is no
non-clab teardown here: containerlab destroys the entire node after a full run.

This emulator does not prove AWS telemetry, real NAT-T, AWS rekey/maintenance
behavior, ECMP, or route limits. A rootful live topology run is required to check
SAs, BGP route installation, EVPN convergence, and data-plane connectivity.
