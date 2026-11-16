# evpn_aws_vpn_sim

Test-only AWS VPN endpoint on the containerlab `tgw` node. Requires the appliance
node image with Libreswan 5.4.1; uses `frr.service` when present, otherwise `frr-container.service`.
The topology supplies the two outside addresses and VPC links. This role enables
forwarding, runs two Libreswan responders, and configures ASN 64512 to advertise
the infra/workload VPC CIDRs and install the on-prem prefix learned over BGP.

`evpn_aws_vpn_sim_ipsec` takes the same secret two-tunnel handoff as
`evpn_onprem_appliance_ipsec`; `simulate.yml` passes it directly. The scenario also
sets `evpn_aws_vpn_sim_management_ip` for SSH and the BGP router ID. Shared inputs
are `tunnel.network_cidr`, `bgp.onprem_asn`, `infra_vpc_cidr`, and `workload_vpc_cidr`.
Secret rendering uses `no_log`, no diffs, and a mode 0600 `/etc/ipsec.secrets`.
The public fixture PSKs are TEST-ONLY.

See [Transport scenarios](../../../e2e/README.md#transport-scenarios) for
scenario selection and emulation limits. Containerlab destroys the VPN simulator node on teardown.
