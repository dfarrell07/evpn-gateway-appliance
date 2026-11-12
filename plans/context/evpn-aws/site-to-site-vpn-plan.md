# AWS Site-to-Site VPN transport

Proposed plan for CORENET-7500. [Provisioning](../../../ansible/roles/evpn_aws_infra/tasks/main.yml)
creates Transit Gateway (TGW), but no VPN; [pending #23’s discovery](https://github.com/openshift/evpn-gateway-appliance/blob/c1e84985ad3dbf6691ff90d57c01222d06748ae9/ansible/playbooks/discover_peers.yml)
and [relay](https://github.com/openshift/evpn-gateway-appliance/blob/c1e84985ad3dbf6691ff90d57c01222d06748ae9/ansible/roles/evpn_cloud_infra/templates/frr-infra-relay.conf.j2)
are not baseline. AWS OpenShift tests remain experimental; release needs an
accountable platform/version support decision or exception.
Jaime Caamano (7498), consulting Vincenzo Palmieri (7515), chooses TGW or a virtual
private gateway (VGW). Test Platform must approve [identity containment and cancellation
cleanup](#aws-test-approvals) before AWS tests. Record [owner, date and evidence](kickoff-decisions.md).

## Delivery and proof

### Questions for owner decision

1. Who approves AWS EVPN support or an exception?
2. Who takes 7501 and records its corrected virtual-interface (VIF) criterion before acceptance?
   Who owns cluster isolation, multipath and BGP Cloud Connector (BCC) coordination?
3. Who coordinates [relay availability and multihoming](#evpn-peering), transport,
   security, VM performance and CI on budgets, gates and cleanup? Does Networking approve
   IPsec for dev/test, and retain the WireGuard code path after migration or remove it?

### Ranked evidence spikes

1. Review support, topology and cloud permissions with owners and Test Platform:
   30–60 minutes, $0 cloud.
2. Prepare local IPsec regression in half–one day, then run 30–60-minute routing,
   /32-filter, tunnel and churn tests; hosts cost extra.
3. Run a one-hour AWS canary with FRR routing software for ~$0.45 with TGW or
   ~$0.30 with VGW.

### Implementation order

Agree contracts and lifecycle ownership: [7708](https://redhat.atlassian.net/browse/CORENET-7708) would implement IPsec/DX host behavior
and validation; [7500](https://redhat.atlassian.net/browse/CORENET-7500) would integrate AWS lifecycle, configuration handoff and acceptance.
After the [spikes](#ranked-evidence-spikes), qualify OpenShift, including second-cluster
isolation and cleanup. Document qualified profiles, recovery, rotation, limits
and release evidence for the tested candidate.

Proposed dev/test migration, pending Networking/CI owner agreement:

1. Implement `tunnel.type: ipsec` in the collection (currently accepted but unimplemented),
   including two tunnels, routing, health checks and teardown; agree the 7708/7515 handoff.
2. Switch the emulation lane to the Libreswan profile below, with a separate AWS-endpoint
   fixture; move VXLAN forwarding off the EVPN relay with 7708/7515 acceptance.
3. Run both transports for a short comparison window (proposed: one week): compare L2/BGP,
   MTU/MSS, failover and runtime; retain WireGuard only as the temporary comparison lane.
4. After equivalent coverage passes, drop WireGuard from CI, then from image packages and
   defaults; owners decide whether to retain its optional code path outside CI.

## Gateway and CI choices

### Gateway options

VPC means virtual private cloud.

| Gateway | Fit and trade-off |
| --- | --- |
| TGW hub | [Shared infra relay with availability independent of clusters](https://gitlab.cee.redhat.com/datucker/evpn-on-cloud/-/blob/1c8e88873af80ea66f6b111638ca1453275cc4e2/docs/design.md); attachment/data fees and isolation policy |
| VGW | Minimal cluster-local relay; optional independent infra relay; lower single-VPC cost; no transit hub |

See the [routing checks](#vteps-and-gateway), [cost model](#cost-model) and
[CI comparison](#ci-on-prow).

## Implementation detail

### Requirements and scope

7498 requires AWS VPN and Direct Connect (DX) and limits WireGuard to development/test;
it does not require WireGuard there. This plan proposes IPsec for dev/test too,
to align with production; this is not a recorded transport decision.
Evidence reflects [baseline 0cd313a](https://github.com/openshift/evpn-gateway-appliance/tree/0cd313a6194ee1b3697b9389f249c675f7e74040), rechecked 2026-11-11.
Target 4.22 (7498's minimum) and 5.x ([OCPSTRAT-3413](https://redhat.atlassian.net/browse/OCPSTRAT-3413) targets 5.1 with 4.22 backports); decision 18 sets the matrix.
OpenShift Ethernet VPN (EVPN), identical in [4.22](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/nw-bgp-evpn-about.adoc) and [5.0](https://github.com/openshift/openshift-docs/blob/a9790d0b28faa2df30204aa69ddc7e65959d2e1e/modules/nw-bgp-evpn-about.adoc), supports primary cluster user-defined networks (CUDNs) only on bare metal;
[Virtualization excludes public-cloud EVPN](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/conditional-virt-choose-a-vm-networking-topology.adoc). AWS `.metal` uses [platform AWS](https://github.com/openshift/installer/blob/0b8b4f3205a7a7d0101e7e41595363f2ab2730f4/pkg/asset/manifests/infrastructure.go).
[7498](https://redhat.atlassian.net/browse/CORENET-7498) and [OCPSTRAT-3413](https://redhat.atlassian.net/browse/OCPSTRAT-3413) seek AWS enablement; checked criteria/comments grant no exception.

The handoff separates transport endpoints, EVPN peers and VTEPs and defines prefixes,
policy, reachability, MTU and owners. 7515 owns native OpenShift integration;
7709 owns MTU, TCP segment sizing (MSS) and do-not-fragment (DF) controls.
7514 qualifies internet mode, 7511 owns security/FIPS, and [CNV-98581](https://redhat.atlassian.net/browse/CNV-98581) reviews VM coverage.

### Current code

The collection implements only WireGuard today; accepting `tunnel.type: ipsec` does not
configure IPsec. Dave Tucker's 2026-08-21 prototype chose WireGuard for NAT convenience
and zero cloud cost, not through a recorded EGA decision.
The [lab private-VIF/TGW pairing](source-audit.md#3-configuration--structure-mismatches) is invalid.
The [prototype](https://gitlab.cee.redhat.com/datucker/evpn-on-cloud/-/blob/1c8e88873af80ea66f6b111638ca1453275cc4e2/docs/design.md) relay avoids full-mesh BGP and centralizes policy, decoupling cloud topology
from on-premises ([HPSTRAT-714](context.md)).

### Design

#### VTEPs and gateway

Use [Unmanaged](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/procedure-enabling-bgp-evpn-primary-cudn.adoc) elastic network-interface (ENI) IPv4 VXLAN endpoints (VTEPs),
as [OVN permits](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/docs/features/bgp-integration/evpn.md).
ECMP provides equal-cost multipath routing; MTU limits packet size.

[TGW VPN](https://docs.aws.amazon.com/vpn/latest/s2svpn/VPNTunnels.html) supports ECMP and up to 1.25 Gbps/tunnel, or 5 Gbps Large Bandwidth Tunnels
at $0.60/hour/connection. VGW caps at 1.25 Gbps/tunnel without ECMP/large tunnels.
[Customer gateway (CGW) dynamic advertisement limits](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html) are 1,000 (TGW) or 100 (VGW).
DX requires [transit VIF → DX gateway → TGW](https://docs.aws.amazon.com/directconnect/latest/UserGuide/direct-connect-transit-gateways.html) (maximum MTU 8500),
or [private VIF → VGW](https://docs.aws.amazon.com/directconnect/latest/UserGuide/create-private-vif.html) in the same Region and [DX gateway](https://docs.aws.amazon.com/directconnect/latest/UserGuide/virtualgateways.html) across Regions
(maximum MTU 9001).

An independent VGW relay needs its own [VGW/VPN](https://docs.aws.amazon.com/vpn/latest/s2svpn/VPC_VPN.html) and [direct cluster peerings](https://docs.aws.amazon.com/vpc/latest/peering/vpc-peering-basics.html).
Cluster VPNs carry VXLAN; separate relay BGP sessions avoid transitive peering.
This adds one appliance VPN per VPC and more peerings/routes.
[One DX gateway supports 20 VGWs](https://docs.aws.amazon.com/directconnect/latest/UserGuide/limits.html).

Require isolated, nonoverlapping VPC ranges. Associate each TGW attachment
[with one lookup table; propagate into selected tables](https://docs.aws.amazon.com/vpc/latest/tgw/how-transit-gateways-work.html).
Add static [VPC subnet routes](https://docs.aws.amazon.com/vpc/latest/tgw/tgw-vpc-attachments.html) through TGW for on-premises VTEP/control and infrastructure/cluster
control traffic; propagation does not update VPC tables. Enable required availability zones.
Filter advertised prefixes at their BGP source. During migration remove owned lab routes
through the infrastructure attachment and relay interface that would bypass IPsec/DX;
same-prefix statics override propagation. Assert routes and capture relay traffic.
Test both tunnels, [VGW asymmetry](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-route-priority.html) and compatible TGW ECMP without assuming single-flow aggregation.

Verify primary-ENI annotations and [all node subnets](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/go-controller/pkg/clustermanager/vtep/controller.go);
[discovery](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/go-controller/pkg/node/controllers/evpn/evpn_node_controller.go) does not automatically identify primary ENIs.
TGW propagation into the [VPN attachment’s table](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html) advertises VPC CIDRs over VPN;
VGW advertises its VPC CIDR.
At relay/appliance IPv4 ingress, reject [OCP VTEP /32s](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/go-controller/pkg/clustermanager/routeadvertisements/controller.go) and VPC/control leaks;
preserve EVPN next hops and independent VTEP covering routes.
OVN-Kubernetes RouteAdvertisements accepts only /32 routes within cluster VTEP CIDRs;
7515 must allow the on-premises VTEP prefix, and tests must assert its installation on workers.
Test withdrawal/replacement, security groups/ACLs, UDP 4789, TCP 179,
return paths and source/destination checks.

#### EVPN peering

Like the prototype, [#23’s](https://github.com/openshift/evpn-gateway-appliance/blob/c1e84985ad3dbf6691ff90d57c01222d06748ae9/ansible/playbooks/discover_peers.yml) [relay](https://github.com/openshift/evpn-gateway-appliance/blob/c1e84985ad3dbf6691ff90d57c01222d06748ae9/ansible/roles/evpn_cloud_infra/templates/frr-infra-relay.conf.j2) currently preserves next hops and terminates WireGuard.
Current appliance BGP is single-hop on the WireGuard inner address; workload sessions are multihop.
For proposed dev/test IPsec and production VPN/DX, peer from an advertised on-premises EVPN address
(update-source, ebgp-multihop) distinct from the IPsec endpoint; VXLAN bypasses the relay.
Consult 7515 on per-cluster discovery, autonomous system numbers, route targets and peering.
Keep underlay BGP on each IPsec inside /30 separate from these EVPN sessions.
Qualify authentication and limits; replacing WireGuard and moving forwarding to the
emulated AWS endpoint changes both and needs 7515/7708 acceptance.
[7503 owns relay high availability; 7502 owns multihoming](delivery-plan.md).

#### Direct Connect

Order DX labs after gateway selection or budget two hosted connections:
each [connection](https://docs.aws.amazon.com/directconnect/latest/UserGuide/limits.html) permits one VIF, non-adjustable. A DX gateway associated with a VGW/private VIF
cannot attach to TGW.
[Allowed prefixes](https://docs.aws.amazon.com/directconnect/latest/UserGuide/allowed-to-prefixes.html) originate TGW advertisements or filter VGW VPC CIDRs;
they do not install forwarding routes.
[Quotas](https://docs.aws.amazon.com/directconnect/latest/UserGuide/limits.html) are 200 AWS-to-on-premises prefixes per TGW (IPv4 and IPv6 together)
and, by default, 100 on-premises prefixes per address family per BGP session, configurable to 1,000.
Qualify [VIF MTU](https://docs.aws.amazon.com/directconnect/latest/UserGuide/WorkingWithVirtualInterfaces.html) and the smallest VPN/DX failover budget, including existing flows.

#### BGP Cloud Connector

Coordinate with BCC without a 7500 dependency. Agree FRR, RouteAdvertisements and
primary-ENI SourceDestCheck ownership. Test startup/deletion to prove its [broad selector](https://github.com/openshift/bgp-cloud-connector/blob/59f8b4b12a6edb33a70e9a04b74009318aff8c48/internal/controller/routeadvertisements.go) cannot advertise PodNetwork routes to EVPN peers.
[BCC 59f8b4b1](https://github.com/openshift/bgp-cloud-connector/blob/59f8b4b12a6edb33a70e9a04b74009318aff8c48/docs/cloud-integration.md) reconciles per-AZ Route Server peers and disables primary-ENI
source/destination checks. Infrastructure owners supply servers/endpoints,
table associations and propagation. Its [CUDNs](https://github.com/openshift/bgp-cloud-connector/blob/59f8b4b12a6edb33a70e9a04b74009318aff8c48/internal/controller/clusterudn.go) provide L3, not EVPN;
[Route Server](https://docs.aws.amazon.com/vpc/latest/userguide/dynamic-routing-route-server.html) updates VPC tables, not TGW.
Dummy VTEPs need per-node VPC routes plus TGW static/Connect; ENI VTEPs use VPC CIDRs.
Return routes must target the selected TGW or [VGW via VPC route propagation/explicit routes](https://docs.aws.amazon.com/vpc/latest/userguide/route-table-options.html#route-tables-vgw), never workers.

#### Test obligations

Use Libreswan at both ends of local/CI emulation: [already installed](../../../image/rhel10/Containerfile),
[RHEL-supported and FIPS-capable](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html-single/configuring_and_managing_networking/index).
Model one route-based VPN connection with [two tunnels](https://docs.aws.amazon.com/vpn/latest/s2svpn/VPNTunnels.html), separate outside endpoints
and FRR BGP (AWS's 10/30-second keepalive/hold) over a distinct, nonreserved link-local /30 per tunnel; emulate CGW-side NAT.
Pin the same explicit [AWS-supported tunnel options](https://docs.aws.amazon.com/vpn/latest/s2svpn/tunnel-configure.html) in emulation and the AWS canary:
IKEv2 only; IKE AES256 (CBC), SHA2-256 integrity/PRF, DH14; ESP AES256 (CBC), SHA2-256, PFS14;
random per-run 64-character pre-shared keys (FIPS-strength; alphanumerics, periods and underscores; no leading zero);
AWS defaults of DPD 40 s/`Clear`,
startup `Add` (CGW initiates), IKE/ESP lifetimes 28,800/3,600 s, rekey margin 270 s/fuzz 100%.
[Libreswan](https://libreswan.org/man/ipsec.conf.5.html) needs [`uniqueids=no`](https://docs.aws.amazon.com/vpn/latest/s2svpn/cgw-best-practice.html) and a nonzero `dpddelay` (IKEv2 times out via `retransmit-timeout`), and its fuzz
only extends the margin; compare observed DPD/rekey timing in the AWS canary.
With NAT-T, [AWS's CBC/SHA2-256 table](https://docs.aws.amazon.com/vpn/latest/s2svpn/cgw-best-practice.html) gives tunnel MTU/MSS 1422/1382;
subtract IPv4 VXLAN's 50 bytes for workload MTU 1372, inner TCP MSS 1332 (IPv4)/1312 (IPv6).
Apply that same budget and bidirectional inner MSS clamp locally and in AWS; test oversized UDP/DF
without relying on [PMTUD (unsupported by AWS VPN)](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html).
Short CI forces rekey/failure; a separately budgeted ≥8-hour soak checks natural IKE/ESP rekeys.

Read back both tunnels’ [TunnelOptionSet via DescribeVpnConnections](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_VpnConnectionOptions.html)
and negotiated algorithms via [GetActiveVpnTunnelStatus](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_GetActiveVpnTunnelStatus.html); assert the pinned profile.
DescribeVpnConnections returns [tunnel pre-shared keys](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_TunnelOption.html) and cannot be scoped by tag;
the readback needs Test Platform approval and a dedicated account/Region with no unrelated VPNs.
Exercise [initiation](https://docs.aws.amazon.com/vpn/latest/s2svpn/initiate-vpn-tunnels.html), [dead-peer detection/rekey](https://docs.aws.amazon.com/vpn/latest/s2svpn/tunnel-configure.html),
[maintenance routing preferences (MED)](https://docs.aws.amazon.com/vpn/latest/s2svpn/routing-vpn-tunnel-updates.html), failover and coordinated
[AWS/host pre-shared-key changes](https://docs.aws.amazon.com/vpn/latest/s2svpn/modify-vpn-tunnel-options.html).
Pin appliance, kernel, IPsec, FRR and OpenShift payloads; test reboot and FIPS.
Reuse [OVN EVPN](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/test/e2e/evpn.go) and [OpenPERouter reflector](https://github.com/openperouter/openperouter/blob/4d69e363fd75b234e258bde4c4252130b50fbe62/e2etests/tests/route_reflector.go) cases against EGA artifacts.

[VPN ceilings](networking-spec.md#required-handoff-to-ciqe) are 1446 tunnel bytes and 1396 inner IPv4 VXLAN bytes;
cipher/NAT can reduce both. CNV must validate the [prototype’s](https://gitlab.cee.redhat.com/datucker/evpn-on-cloud/-/blob/1c8e88873af80ea66f6b111638ca1453275cc4e2/docs/design.md) expected migration failure at reduced MTU;
7514 owns internet-mode acknowledgement.
CNV owners set migration goodput, dirty rate, concurrency and recovery;
standard tunnels cap at [140k packets/second](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html). Qualify large tunnels separately.
Measure flush time and VPN outage as relay loss withdraws EVPN routes and flushes
MAC forwarding entries despite VXLAN bypass. 7503/7515 must qualify [graceful restart](https://docs.frrouting.org/en/latest/bgp.html#bgp-gr-support-for-l2vpn-evpn).

Allow 1–2 hours for OpenShift [routing checks](#vteps-and-gateway); the two-cluster network costs $0.265/hour plus extras.
Cap capacity/failover at two hours: $0.43 standard or $1.53 large-network cost,
including CGW IP. Budget soaks separately.

### Cost model

Estimate: 5–8 engineering days (collection 3–5, fixture 1–2, comparison/cleanup 1), excluding
owner review and AWS approval. Local IPsec has no VPN charges but needs a rootful runner with
XFRM/ESP support, qualified before switching CI; ~2–5 extra minutes per run is provisional.

[Oregon fixtures](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonVPC/current/us-west-2/index.json) include one VPN, two IPv4s and attachments ([billing](https://aws.amazon.com/vpn/pricing/)).

| Fixture | Hour | 24-hour leak |
| --- | --- | --- |
| VGW, one cluster VPC | $0.06 | $1.44 |
| TGW: infra, one cluster | $0.21 | $5.04 |
| TGW: infra, two clusters | $0.26 | $6.24 |
| Large TGW: infra, one cluster | $0.76 | $18.24 |

Added cluster/DX attachments cost $0.05/hour; [TGW ingress](https://aws.amazon.com/transit-gateway/pricing/) costs $0.02/GB.
Route Server costs $0.75/endpoint-hour; CGW IPv4 costs $0.005/hour.
Four daily one-hour TGW/FRR runs cost ~$1.79; four-hour nightly OpenShift costs
~$6.32 (one cluster) or $11.13 (two). See [assumptions](#cost-assumptions).

### CI on Prow

| Lane | Fixture | Coverage and limits |
| --- | --- | --- |
| Proposed local IPsec | Two-tunnel Libreswan/FRR AWS-endpoint fixture, relay outside VXLAN path; no OpenShift | Emulated endpoint, no managed VPN, TGW/VGW route tables, AWS ECMP or route limits; FIPS crypto provider follows runner host, so non-FIPS runs do not qualify production |
| AWS + FRR | Proposed canary: TGW/VGW, two real VPN tunnels, FIPS-enabled candidate CGW, separate EC2 relay; no OpenShift | Catches managed-peer interoperability, route tables/ECMP/limits, public-IP CGW/NAT-T, and production RHEL FIPS provider; inject tunnel replacement and record MED/failover; count maintenance coverage only when it occurs |
| AWS + IPI | Same AWS canary profile, real OpenShift on 4.22 and the 5.x target; 4.22 → 5.x update if offered | Catches native OCP routing/MTU and release differences; every target version needs an explicit nonzero EVPN case count; OVN-K OpenShift EVPN tests require an [external FRR peer](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/openshift/test/infraprovider/openshift.go) supplied only by bare-metal setup: adapt that setup for reuse or provide equivalent EGA assertions; Test Platform approval, quotas/support; stock [non-metal workers](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/conf/aws/ipi-conf-aws-ref.yaml), no CNV |

[IPI](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/aws/ovn/ipi-aws-ovn-workflow.yaml) is the proposed AWS lane; Jaime and CI/QE owners choose cadence and gates.
[Baremetalds](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/baremetalds/e2e/bgp-vip/ovn-bgp/evpn/verify/baremetalds-e2e-bgp-vip-ovn-bgp-evpn-verify-commands.sh) runs supported bare-metal EVPN but not AWS interfaces.

### Cost assumptions

FRR assumes a native AMI, m6i.xlarge CGW and two t3.small relay/peer instances:
~$0.23 [Linux compute](https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ec2-ondemand-without-sec-sel/US%20West%20%28Oregon%29/Linux/index.json) plus $0.215 TGW network/hour.
OpenShift uses six m6i.xlarge instances/cluster plus CGW and relay.
Durations are assumed; both exclude bootstrap, LB/NAT, storage, licensing,
data, DX ports/partners and metal/CNV.

### CI setup and fixtures

Keep the Cluster Network Operator (CNO) managed while applying
[route advertisements/FRR provider](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/nw-route-advertisements-enable.adoc) and [local gateway/global IP forwarding](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/procedure-enabling-bgp-evpn-primary-cudn.adoc).
PerfScale [5.0 network-workloads (14h)](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/config/openshift-eng/ocp-perfscale/openshift-eng-ocp-perfscale-main__aws-5.0-nightly-x86.yaml) includes EVPN [setup](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift-qe/bgp-setup/openshift-qe-bgp-setup-commands.sh);
[5.1 evpn (6h)](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/config/openshift-eng/ocp-perfscale/openshift-eng-ocp-perfscale-main__aws-5.1-nightly-x86.yaml) omits it. Setup unmanages the Cluster Version Operator and CNO
and replaces FRR; neither proves EGA parity.

Replace [IKEv1/Quagga](https://github.com/aws-samples/vpn-gateway-strongswan/blob/6c1caab6cb53c383ace6e4cc834d2c1e27ef924a/vpn-gateway-strongswan.yml) in [AWS strongSwan](https://github.com/aws-samples/vpn-gateway-strongswan/blob/6c1caab6cb53c383ace6e4cc834d2c1e27ef924a/README.md) and [static routing](https://github.com/aws-samples/sample-eks-hybrid-nodes-resilience/blob/11eebf6174d3862088f19a361cab73156a874159/infrastructure/cloudformation/eks-hybrid-datacenter.yaml) in
[Libreswan-VXLAN](https://github.com/aws-samples/sample-eks-hybrid-nodes-resilience/blob/11eebf6174d3862088f19a361cab73156a874159/README.md) fixtures before ECMP qualification.
The [prototype appliance](https://gitlab.cee.redhat.com/datucker/evpn-on-cloud/-/blob/1c8e88873af80ea66f6b111638ca1453275cc4e2/docs/design.md) uses Libreswan IPsec as CGW and AWS inside addresses for BGP.
Use an unattached customer VPC with [static public IP](https://docs.aws.amazon.com/vpn/latest/s2svpn/cgw-options.html), UDP 500/4500 and no bypass route.
Test CGW-initiated NAT-T behind NAT; register its public IP and measure MTU.
Nested fixtures need [supported KVM](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nested-virtualization.html) and separate budget; AWS omits physical WAN conditions.

### Regional leases

Align EC2_REGION, REGION and AMIs with LEASED_RESOURCE; otherwise lease only
us-west-2. Prove non-Oregon provisioning/cleanup for multi-Region leases
([provisioner](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/image-based/infra/aws/ec2/openshift-image-based-infra-aws-ec2-commands.sh),
[defaults](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/image-based/infra/aws/ec2/openshift-image-based-infra-aws-ec2-ref.yaml),
[cleanup](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/aws/deprovision/stacks/aws-deprovision-stacks-commands.sh),
[job](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/config/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main.yaml)).

### AWS test approvals

Deliver [pipeline profile requirements](pipeline-spec.md#clusters-and-accounts) ([how-to](https://docs.ci.openshift.org/how-tos/adding-a-cluster-profile/)):

- Supply a funded account, IAM user, cluster-secrets bundle and IPI Route53 base domain.
- Obtain quotas for the selected gateway, VPN connections, customer gateways, Elastic IPs and OpenShift clusters; default TGW quota is [five/account/Region](https://docs.aws.amazon.com/vpc/latest/tgw/transit-gateway-quotas.html).
- Register an owned cluster-profiles-config entry and dedicated Boskos quota slice with regional headroom.

[Profiles expose credentials to all steps](https://docs.ci.openshift.org/how-tos/adding-a-cluster-profile/), including [PR-built ansible-test-runner](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/evpn-gateway-appliance/e2e/openshift-evpn-gateway-appliance-e2e-ref.yaml)
via CLUSTER_PROFILE_DIR.
Prove least privilege and tag containment across created identities/keys and
passed roles before the canary ([users](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/aws/provision/iam-user/aws-provision-iam-user-commands.sh)/[roles](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/conf/aws/user-min-permissions/ipi-conf-aws-user-min-permissions-commands.sh)/[EC2](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/image-based/infra/aws/ec2/openshift-image-based-infra-aws-ec2-commands.sh)).
Use [enforced permission boundaries](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html) or approved precreated roles.
Choose IPI Cloud Credential Operator (CCO) [mint](https://github.com/openshift/openshift-docs/blob/21de7e2d64fab1a65ba8ca4795e7f79591212049/modules/cco-about-default-behaviors.adoc) with proven user/role/key containment
([permissions](https://github.com/openshift/openshift-docs/blob/21de7e2d64fab1a65ba8ca4795e7f79591212049/modules/mint-mode-permission-requirements.adoc)), or Manual/STS denying user/key creation; retain [Prow trust/ok-to-test](https://docs.prow.k8s.io/docs/life-of-a-prow-job/).
For each AWS lane, Test Platform must approve a cancellation grace period covering, in order:
interrupted-step termination; a CGW/relay diagnostic snapshot (SA metadata, routes, journals) free of PSKs and IKE/ESP keys;
fixture cleanup; remaining diagnostics; and all teardown, each time-limited.
Prove cancellation cleanup before enabling each AWS lane.

### Cancellation mechanics

[IPI](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/deprovision/ipi-deprovision-chain.yaml) permits [2h gather-extra](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/gather/extra/gather-extra-ref.yaml) before [60m destroy](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/deprovision/deprovision/ipi-deprovision-deprovision-ref.yaml);
default [grace is 1h](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/core-services/prow/02_config/_config.yaml).
Register each CGW/VPN/TGW/attachment CloudFormation stack in
`SHARED_DIR/to_be_removed_cf_stack_list` in creation order before creating it;
`aws-deprovision-stacks` deletes only listed stacks, in reverse order, and silently skips an absent list.
Journal other resources by job ID; keep job-ID tags for reconciliation.
Run [aws-deprovision-stacks](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/aws/deprovision/stacks/aws-deprovision-stacks-commands.sh) before [ipi-aws-post](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/aws/post/ipi-aws-post-chain.yaml) or, for STS,
[ipi-aws-post-manual-oidc-sts](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/aws/post/manual-oidc-sts/ipi-aws-post-manual-oidc-sts-chain.yaml) (adds OIDC/credentials deprovision);
await attachment ENI removal before [VPC deletion](https://docs.aws.amazon.com/vpc/latest/userguide/delete-vpc.html).
Confirm TGW/VPN/CGW/EIP reapers with Test Platform; test partial-failure cleanup,
byte caps and artifacts free of PSKs and IKE/ESP keys (no raw `ip xfrm state`).
Two-cluster CI needs [custom provision](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/cucushift/installer/rehearse/aws/cases/multi-clusters-one-phz/provision/cucushift-installer-rehearse-aws-cases-multi-clusters-one-phz-provision-commands.sh) and [independent per-cluster cleanup that tolerates missing metadata and reports failures after attempting every cluster](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/cucushift/installer/rehearse/aws/cases/multi-clusters-one-phz/deprovision/cucushift-installer-rehearse-aws-cases-multi-clusters-one-phz-deprovision-commands.sh) (one-VPC prior art).
