# evpn_onprem_appliance

Configures the on-prem side of the EVPN fabric: the transport endpoint, the
VLAN trunk interface, per-stretch VXLAN interfaces and bridges, and FRR
configured as the on-prem VTEP.

See [`meta/argument_specs.yml`](meta/argument_specs.yml) for the full input
schema (`tunnel`, `stretches`, `trunk_interface`, `frr_image`, `bgp`,
`evpn_onprem_appliance_ipsec`, `infra_vpc_cidr`, `workload_vpc_cidr`, `ocp_pod_network_cidr`). The latter
three (plus `tunnel.network_cidr`) all default to the lab/dev values below if
left unset — only override them if your VPC/pod-network CIDRs differ.

## AWS Site-to-Site VPN (`tunnel.type: ipsec`)

This transport is for development and testing. Set `tunnel.onprem_ip` to the
appliance VTEP address, `tunnel.network_cidr` to the network advertised to AWS
(default `10.44.44.0/24`), and `bgp.onprem_asn` to the AWS customer gateway ASN.
Set `infra_relay_host` to the relay inventory hostname with a `private_ip` host
variable. `tunnel.cloud_ip` and `tunnel.port` are used only by WireGuard.

Supply `evpn_onprem_appliance_ipsec` from the secret `evpn_aws_infra_vpn` handoff
or an equivalent dictionary through Ansible Vault; see the AWS role's
[returned facts](../evpn_aws_infra/README.md#returned-facts) and this role's
[argument spec](meta/argument_specs.yml) for the handoff schema.

Never log or persist the handoff. Validation and tasks consuming it use
`no_log`; the only persistent PSK copy managed by this role is
`/etc/ipsec.d/ega-aws.secrets` (root-owned, mode `0600`, diffs disabled).

The role installs Libreswan on non-bootc hosts; bootc images must already
contain Libreswan 5.4 or later with XFRM interface support. It manages
`/etc/ipsec.conf` (stock RHEL content with `uniqueids=no` added under `config setup`),
`/etc/ipsec.d/ega-aws.conf` and the secrets file, enables/starts the `ipsec`
service, and restarts it when these files change. The packaged
`/etc/ipsec.secrets` must include `/etc/ipsec.d/*.secrets`. The appliance
initiates `ega-aws-1` and `ega-aws-2` with the tunnel profile pinned on the AWS side
(see the `evpn_aws_infra` README), plus DPD delay 10 seconds and retransmit timeout
40 seconds. On bootc hosts, earlier deployments keep their own copy of `/etc`,
including the secrets file, until they are pruned. The `0.0.0.0/0` selectors are route-based IPsec policy only;
neither BGP nor VPC routes ever carry `0.0.0.0/0` (OSD/ROSA do not support
routing all traffic over a private connection).

Libreswan manages `ipsec1`/`ipsec2`, each with its customer gateway inside
address and `/30` prefix. The documented
[`leftupdown=""`](https://libreswan.org/man/ipsec.conf.5.html) disables the
updown script's default-route attempt; Pluto manages XFRM interfaces and FRR
manages routes. `overlapip=yes` permits both identical `0.0.0.0/0` policies:
Libreswan 5.4's [policy ownership check](https://github.com/libreswan/libreswan/blob/v5.4/programs/pluto/kernel.c)
does not distinguish their different XFRM IDs. nmstate persistently assigns
`tunnel.onprem_ip/32` to the dummy interface `ega-vtep`, with owned profile
`ega-dummy-vtep`, even with no stretches. The different profile name ensures
nmstate returns `profile-name` for the existing ownership/prune logic.
VXLAN continues to use
this address locally. The ownership reconcile removes the dummy when
switching to WireGuard; teardown also removes it without recreating it.

FRR peers with both AWS inside addresses using eBGP and timers `10 30`,
advertises only `tunnel.network_cidr`, and accepts only `infra_vpc_cidr` and
`workload_vpc_cidr` exactly. The network's blackhole route ensures it can be
advertised. The EVPN neighbor is
the relay's `private_ip`, with `ebgp-multihop 4`, source
`tunnel.onprem_ip`, and only the `l2vpn evpn` address family. Existing VNI
blocks and the EVPN maximum-prefix limit remain in place. VXLAN traffic
flows directly through the VPN/TGW to workload VTEPs.
Failover relies on BGP timers `10/30` and DPD with action `clear`.
The AWS VPN peers use no BFD because AWS VPN endpoints do not offer BFD.

Teardown or switching away from IPsec unloads the two owned connections and
their SAs if Libreswan is running, removes the owned connection configuration/secrets, and rereads
secrets. It leaves `/etc/ipsec.conf` in place to preserve the stock crypto-policy
and `/etc/ipsec.d/*.conf` includes and leaves unrelated loaded connections running.

The host needs reachability to both AWS public endpoints (IKE/UDP 500 and
NAT-T/UDP 4500, or ESP without NAT). This role does not configure a host
firewall. Check both Child SAs with `ipsec trafficstatus`, both underlay peers
with `show bgp ipv4 unicast summary`, and the relay with
`show bgp l2vpn evpn summary` in FRR.

MTU budget (a limit, not enforced): AWS VPN tunnels carry at most 1446 bytes, or 1438 with
NAT-T and AES-GCM, and VXLAN adds 50, leaving a 1388-byte workload MTU (inner TCP MSS 1348
for IPv4); AWS VPN does not support path MTU discovery
([VPN quotas](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html)). There is no
MTU/MSS/DF control yet (CORENET-7709), so this does not qualify production workload traffic. Direct Connect is not implemented. This is the
two-tunnel AWS TGW case only; HA, FIPS validation and host hardening remain
outside this implementation.

## Known limitations (tracked, not fixed by this role)

- The on-prem networking (nmstate, `tasks/nm_networking.yml`) is exercised by
  the Molecule lane against a veth stand-in trunk; it is not yet validated
  against actual hardware or a real tagged customer trunk (source-audit.md).
- `direct-connect` is accepted but has no implementation yet.
- WireGuard and EVPN have no inbound/outbound route policy beyond a
  defensive EVPN `maximum-prefix`; IPsec underlay IPv4 has the VPC/VTEP prefix
  lists described above. See the comment at the top of
  `templates/frr-onprem-appliance.conf.j2`.

## Example

```yaml
- hosts: onprem_appliances
  become: true
  roles:
    - evpn_onprem_appliance
  vars:
    infra_relay_host: infra-router
    tunnel:
      type: wireguard
      port: 51820
      onprem_ip: 10.44.44.1
      cloud_ip: 10.44.44.2
      # network_cidr: 10.44.44.0/24   # optional; defaults shown
    bgp:
      onprem_asn: 65044
      infra_asn: 65100
      workload_asn: 65200
    stretches:
      - vlan: 100
        name: production
        subnet: 10.42.1.0/24
        onprem_gateway: 10.42.1.1
        cloud_gateway: 10.42.1.2
    trunk_interface: trunk0
    frr_image: quay.io/frrouting/frr:10.5.3
```
