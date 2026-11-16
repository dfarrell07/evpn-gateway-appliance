# evpn_health_check

Read-only validation suite for the EVPN fabric: BGP session state, EVPN
prefix counts, VXLAN interface presence/absence, and end-to-end ping checks.
Tasks are conditional on inventory group membership, so it's safe to apply
to `hosts: all` (see `playbooks/health-check.yml`).

See [`meta/argument_specs.yml`](meta/argument_specs.yml) for the full input
schema (`stretches`, `tunnel`).

No infrastructure changes are made by this role.

For `tunnel.type: ipsec`, appliance checks require Child SAs for both
Libreswan connections (`ega-aws-1`, `ega-aws-2`), exactly two IPv4 underlay
BGP peers in `Established`, and an established `l2vpn evpn` session to the
relay's private IP. `ipsec trafficstatus` lists Child SAs, so an IKE SA alone
does not pass. The relay checks its on-prem peer in `l2vpn evpn`, where that
neighbor is activated. These checks need no PSKs or AWS credentials and print
only connection/peer states for the IPsec-specific checks. WireGuard keeps
its existing transport and BGP checks.

The deploy and health-check playbooks separately include
`evpn_aws_infra` with `tasks_from: vpn_status` on the controller when
`evpn_aws_infra_vpn_check_telemetry` is true and the transport is IPsec.
That opt-in check requires AWS CLI credentials with
`ec2:DescribeVpnConnections`; see the AWS role README. It is disabled in
emulated VPN inventories.
