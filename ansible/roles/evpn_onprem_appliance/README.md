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
or an equivalent dictionary through Ansible Vault. It requires:

| Field | Meaning |
| --- | --- |
| `customer_gateway_ip` | Static public IPv4 address registered with AWS; the IKE identity, including when the appliance is behind NAT. |
| `tunnels` | Exactly two distinct tunnels, numbered by sorted `inside_cidr`. |
| `tunnels[].outside_ip` | AWS public endpoint and IKE identity. |
| `tunnels[].inside_cidr` | Canonical `/30` in `169.254.0.0/16`. |
| `tunnels[].aws_inside_ip` | First usable address in the `/30`; AWS underlay BGP neighbor. |
| `tunnels[].cgw_inside_ip` | Second usable address in the `/30`; appliance IPsec interface address. |
| `tunnels[].aws_bgp_asn` | AWS gateway ASN; must differ from the appliance ASN. |
| `tunnels[].cgw_bgp_asn` | Must equal `bgp.onprem_asn`. |
| `tunnels[].secret_preshared_key` | Secret AWS PSK: 8–64 letters, digits, periods or underscores; must not start with `0`. |

Never log or persist the handoff. Validation and tasks consuming it use
`no_log`; the only persistent PSK copy managed by this role is
`/etc/ipsec.d/ega-aws.secrets` (root-owned, mode `0600`, diffs disabled).
The automatic role argument check accepts this field as `raw`: its nested
dictionary schema is checked with explicit assertions and generic failure
messages under `no_log` in `tasks/ipsec.yml`. Ansible's validation action can
expose malformed values in type errors even when `no_log: true` is set.
Optional AWS `connection_id`, `customer_gateway_id` and `gateway` metadata is
accepted without being used by the host configuration.

The role installs Libreswan on non-bootc hosts; bootc images must already
contain Libreswan 5.4 or later with XFRM interface support. It manages
`/etc/ipsec.conf` (`uniqueids=no`, includes `/etc/ipsec.d/*.conf`),
`/etc/ipsec.d/ega-aws.conf` and the secrets file, enables/starts the `ipsec`
service, and restarts it when these files change. The packaged
`/etc/ipsec.secrets` must include `/etc/ipsec.d/*.secrets`. The appliance
initiates `ega-aws-1` and `ega-aws-2` using IKEv2, AES-256-GCM, SHA2-256 for
IKE, DH group 14, PFS, phase lifetimes 28800/3600 seconds, rekey margin
270 seconds with 100 percent fuzz, DPD delay 10 seconds and retransmit timeout
40 seconds. Both traffic selectors are `0.0.0.0/0`.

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
`workload_vpc_cidr` and their more-specific IPv4 routes (`le 32`). The
network's blackhole route ensures it can be advertised. The EVPN neighbor is
the relay's `private_ip`, with `ebgp-multihop 4`, source
`tunnel.onprem_ip`, and only the `l2vpn evpn` address family. Existing VNI
blocks and the EVPN maximum-prefix limit remain in place. IPsec spells the
VNI `route-target` commands in full, as required by FRR 10.6; the WireGuard
render retains its existing spelling. VXLAN traffic
flows directly through the VPN/TGW to workload VTEPs.

Teardown unloads the two owned connections and their SAs if Libreswan is
running, removes the owned configuration/secrets, and removes the global
configuration only if it carries this role's ownership marker. It leaves
unrelated loaded connections running.

The host needs reachability to both AWS public endpoints (IKE/UDP 500 and
NAT-T/UDP 4500, or ESP without NAT). This role does not configure a host
firewall. Check both Child SAs with `ipsec trafficstatus`, both underlay peers
with `show bgp ipv4 unicast summary`, and the relay with
`show bgp l2vpn evpn summary` in FRR.

There is no MTU/MSS/DF control yet (CORENET-7709), so this does not qualify
production workload traffic. Direct Connect is not implemented. This is the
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
