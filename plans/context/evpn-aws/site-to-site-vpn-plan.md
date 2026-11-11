# AWS Site-to-Site VPN transport

CORENET-7500 is an unapproved proposal. [Provisioning](../../../ansible/roles/evpn_aws_infra/tasks/main.yml) creates an AWS Transit Gateway
(TGW), but no VPN; [#23’s discovery](https://github.com/openshift/evpn-gateway-appliance/blob/c1e84985ad3dbf6691ff90d57c01222d06748ae9/ansible/playbooks/discover_peers.yml) and [relay](https://github.com/openshift/evpn-gateway-appliance/blob/c1e84985ad3dbf6691ff90d57c01222d06748ae9/ansible/roles/evpn_cloud_infra/templates/frr-infra-relay.conf.j2) are not baseline. AWS OpenShift tests
remain experimental: release needs an accountable platform/version support decision
or exception. Jaime Caamano (7498), consulting Vincenzo Palmieri (7515), chooses the
gateway. TGW with shared infrastructure looks better for multiple clusters; a
virtual private gateway (VGW) remains a single-cluster option. Assign 7501 and correct
its virtual-interface criterion. Agree the proposed 7708/7500 handoff, responsibilities,
budgets and gates. Test Platform must approve [identity containment and cancellation
cleanup](#aws-test-approvals) before AWS tests. Start with the 30–60-minute owner/Test Platform review
($0 cloud), then local IPsec, AWS routing and OpenShift qualification. Record
[owner, date and evidence](kickoff-decisions.md).

## Delivery and proof

### Questions for owner decision

1. Who approves the AWS EVPN support scope or exception?
2. Which gateway will Jaime choose with Vincenzo (7515)? Assign 7501 and record
   its corrected virtual-interface criterion, cluster isolation, multipath routing
   and BGP Cloud Connector (BCC) ownership.
3. Who coordinates relay high availability (7503), multihoming (7502), transport
   (7708), security, virtual-machine performance and CI on budgets, gates and cleanup?

### Ranked evidence spikes

1. Review support, topology and cloud permissions with owners and Test Platform:
   30–60 minutes, $0 cloud.
2. Prepare local IPsec regression in half–one day, then run 30–60-minute routing,
   /32-filter, tunnel and churn tests; hosts cost extra.
3. Run a one-hour AWS canary with FRR routing software for ~$0.45 with TGW or
   ~$0.30 with VGW.

### Implementation order

Agree contracts and lifecycle ownership first. We propose that [7708](https://redhat.atlassian.net/browse/CORENET-7708) implement
IPsec/DX host behavior and transport validation, while [7500](https://redhat.atlassian.net/browse/CORENET-7500)
integrates AWS lifecycle, configuration handoff and acceptance. Qualify local IPsec regression,
then AWS/FRR routing and OpenShift, including second-cluster isolation and cleanup.
Document qualified profiles, recovery, rotation and limits, with release evidence
tied to the tested candidate.

## Gateway and CI choices

### Gateway options

VPC means virtual private cloud.

| Choice | TGW hub | VGW profile |
| --- | --- | --- |
| Topology | Shared infra relay, independent of clusters | Minimal: cluster-local relay; optional independent infra relay |
| Trade-off | Shared hub, attachment/data fees and isolation policy | Lower single-VPC cost; no transit hub |

See the [routing checks](#vteps-and-gateway), [cost model](#cost-model) and
[CI comparison](#ci-on-prow) for the conditions behind this choice.

## Implementation detail

### Requirements and scope

7498 requires AWS VPN and Direct Connect (DX); WireGuard is for development and tests.

Evidence was rechecked on 2026-11-11 against
baseline [`0cd313a`](https://github.com/openshift/evpn-gateway-appliance/tree/0cd313a6194ee1b3697b9389f249c675f7e74040).

Support evidence: [OpenShift 4.22 limits Ethernet VPN (EVPN) on primary cluster user-defined networks (CUDNs) to bare metal](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/nw-bgp-evpn-about.adoc);
[Virtualization excludes public-cloud EVPN](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/conditional-virt-choose-a-vm-networking-topology.adoc).
AWS `.metal` remains [platform AWS](https://github.com/openshift/installer/blob/0b8b4f3205a7a7d0101e7e41595363f2ab2730f4/pkg/asset/manifests/infrastructure.go).
[7498](https://redhat.atlassian.net/browse/CORENET-7498) and
[OCPSTRAT-3413](https://redhat.atlassian.net/browse/OCPSTRAT-3413) seek AWS enablement;
checked criteria/comments grant no exception.

The handoff separates transport endpoints, EVPN peers and VTEPs.
It defines prefixes, routing policy, reachability, MTU and ownership.
7515 owns native OpenShift integration; 7709 implements MTU, TCP segment sizing
(MSS) and do-not-fragment (DF) controls. 7514 qualifies OpenShift internet mode;
7511 covers security and FIPS compliance;
[CNV-98581](https://redhat.atlassian.net/browse/CNV-98581) reviews VM coverage.

### Current code

The [lab private-VIF/TGW pairing](source-audit.md#3-configuration--structure-mismatches)
is invalid. Before claiming acceptance, 7501’s owner must rewrite and record the
chosen-profile criterion.

The [prototype](https://gitlab.cee.redhat.com/datucker/evpn-on-cloud/-/blob/1c8e88873af80ea66f6b111638ca1453275cc4e2/docs/design.md)
relay avoids full-mesh BGP, centralizes policy, decouples on-premises from cloud
topology and keeps relay availability independent of clusters, matching
[HPSTRAT-714’s scope](context.md).

### Design

#### VTEPs and gateway

Multipath routing (ECMP) uses equal-cost paths;
MTU is the packet-size limit.
Use [Unmanaged](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/procedure-enabling-bgp-evpn-primary-cudn.adoc)
network-interface IPv4 addresses as VXLAN tunnel endpoints (VTEPs), the [node-IP case OVN permits](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/docs/features/bgp-integration/evpn.md).

| Choice | TGW hub | VGW profile |
| --- | --- | --- |
| [VPN](https://docs.aws.amazon.com/vpn/latest/s2svpn/VPNTunnels.html) | ECMP; up to 1.25 Gbps/tunnel, or 5 Gbps with Large Bandwidth Tunnels at $0.60/hour/connection | Up to 1.25 Gbps/tunnel; no ECMP or Large Bandwidth Tunnels |
| [Routing](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html) | Static VPC subnet routes; up to 1,000 dynamic routes from CGW | VPC route propagation; up to 100 dynamic routes from CGW |
| DX virtual interface (VIF) | [Transit VIF → DX gateway → TGW](https://docs.aws.amazon.com/directconnect/latest/UserGuide/direct-connect-transit-gateways.html); maximum MTU 8500 | [Private VIF → VGW](https://docs.aws.amazon.com/directconnect/latest/UserGuide/create-private-vif.html) directly in the same Region; a [DX gateway](https://docs.aws.amazon.com/directconnect/latest/UserGuide/virtualgateways.html) can reach other Regions; maximum MTU 9001 |

For an independent relay, give its VPC a [VGW/VPN](https://docs.aws.amazon.com/vpn/latest/s2svpn/VPC_VPN.html)
and [peer it directly](https://docs.aws.amazon.com/vpc/latest/peering/vpc-peering-basics.html)
with each cluster VPC. Each cluster’s VGW/VPN carries VXLAN directly; the relay
terminates separate BGP sessions. This avoids transitive peering but adds one
appliance VPN per VPC and more peerings and routes.
[One DX gateway can reach 20 VGWs](https://docs.aws.amazon.com/directconnect/latest/UserGuide/limits.html).

Approve isolation and nonoverlapping VPC ranges. Verify VTEP discovery, independent
covering routes, leak filters, both tunnels and claimed multipath behavior through
the [routing checks](#vteps-and-gateway).

Associate each TGW attachment [with one lookup table; propagation can target several selected tables](https://docs.aws.amazon.com/vpc/latest/tgw/how-transit-gateways-work.html).
Filter advertised prefixes at their BGP source. Add [subnet routes](https://docs.aws.amazon.com/vpc/latest/tgw/tgw-vpc-attachments.html)
through TGW for on-premises VTEP/control prefixes and infrastructure/cluster control
traffic; propagation does not populate VPC tables. Enable each required availability zone.
Remove owned WireGuard-only routes through the infrastructure attachment and relay
interface before VPN/DX; same-prefix static routes override propagated routes.
Assert routing and capture relay traffic. A [preferred VGW tunnel](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-route-priority.html)
need not match the return path. Test both tunnels and compatible TGW ECMP paths
without assuming single-flow aggregation.

Verify primary network-interface (ENI) annotations and [every node’s subnet coverage](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/go-controller/pkg/clustermanager/vtep/controller.go);
[discovery](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/go-controller/pkg/node/controllers/evpn/evpn_node_controller.go) does not identify AWS primary ENIs automatically.
TGW propagation into the [VPN attachment’s table](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html)
advertises VPC CIDRs over VPN; DX uses allowed prefixes, while VGW advertises its VPC CIDR.
At IPv4 ingress on the relay and appliance, reject
[OCP-advertised VTEP /32 routes](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/go-controller/pkg/clustermanager/routeadvertisements/controller.go)
and leaked VPC/control prefixes. Preserve EVPN next hops and separate routes
covering the VTEP addresses. Test withdrawal, replacement, security groups,
network access lists, UDP 4789, TCP 179, return paths and source/destination checks.

#### EVPN peering

Moving test-only WireGuard forwarding to another fixture changes #23/the prototype
and needs 7515/7708 acceptance.

In pending [#23](https://github.com/openshift/evpn-gateway-appliance/blob/c1e84985ad3dbf6691ff90d57c01222d06748ae9/ansible/playbooks/discover_peers.yml),
the [next-hop-preserving relay](https://github.com/openshift/evpn-gateway-appliance/blob/c1e84985ad3dbf6691ff90d57c01222d06748ae9/ansible/roles/evpn_cloud_infra/templates/frr-infra-relay.conf.j2)
terminates WireGuard, as in the prototype; its single appliance peer uses single-hop
BGP on the WireGuard inner address, while workload peers use multihop.
For VPN/DX, advertise an on-premises EVPN peering address and
configure update-source and ebgp-multihop. This address must be separate from the
IPsec endpoint. VXLAN traffic bypasses the relay.
Consult 7515 on per-cluster
discovery, autonomous system numbers, route targets and peering.
[7503 owns relay high availability; 7502 owns multihoming](delivery-plan.md).
Qualify authentication and limits.

#### Direct Connect

Order the DX lab after gateway selection, or budget two hosted connections.

[Allowed prefixes](https://docs.aws.amazon.com/directconnect/latest/UserGuide/allowed-to-prefixes.html)
originate advertisements for TGW, but filter VPC CIDRs for VGW; they do not create
missing forwarding routes. [Quotas](https://docs.aws.amazon.com/directconnect/latest/UserGuide/limits.html)
include 200 AWS→on-premises prefixes/TGW
(IPv4+IPv6 combined), and default 100 on-premises prefixes per BGP session/family,
configurable to 1,000. Qualify
[actual VIF MTU](https://docs.aws.amazon.com/directconnect/latest/UserGuide/WorkingWithVirtualInterfaces.html)
and the smallest VPN/DX failover budget, including existing flows.
A [hosted connection](https://docs.aws.amazon.com/directconnect/latest/UserGuide/limits.html)
allows one VIF, non-adjustable; a DX gateway already associated with a VGW/private
VIF cannot attach to TGW.

#### BGP Cloud Connector

Coordinate with BCC; 7500 does not depend on it.

Agree who owns FRR,
RouteAdvertisements and the primary network interface’s source/destination-check
setting. Test startup and deletion to prove BCC’s [broad selector](https://github.com/openshift/bgp-cloud-connector/blob/59f8b4b12a6edb33a70e9a04b74009318aff8c48/internal/controller/routeadvertisements.go)
cannot advertise PodNetwork routes to EVPN peers.

[BCC `59f8b4b1`](https://github.com/openshift/bgp-cloud-connector/blob/59f8b4b12a6edb33a70e9a04b74009318aff8c48/docs/cloud-integration.md)
reconciles per-AZ Route Server peers and disables primary-ENI SourceDestCheck. Infrastructure
owners provide Route Servers/endpoints and table associations/propagation.
Its [CUDNs](https://github.com/openshift/bgp-cloud-connector/blob/59f8b4b12a6edb33a70e9a04b74009318aff8c48/internal/controller/clusterudn.go)
provide L3 reachability, not EVPN. [Route Server](https://docs.aws.amazon.com/vpc/latest/userguide/dynamic-routing-route-server.html)
updates VPC, not TGW, tables. Dummy VTEPs need per-node VPC routes plus
TGW static/Connect; ENI VTEPs use VPC CIDRs. Return routes to on-premises must target
the selected gateway—TGW for the hub or [VGW via propagation/explicit routes](https://docs.aws.amazon.com/vpc/latest/userguide/route-table-options.html#route-tables-vgw)—never workers.

#### Test obligations

Test network interfaces, isolation and replacement in OpenShift for 1–2 hours;
the two-cluster network costs $0.265/hour plus extras.
Cap capacity/failover tests at two hours: $0.43 standard or $1.53 large-network
cost, including the customer gateway (CGW) IP. Budget soaks separately.

The [VPN budget](networking-spec.md#required-handoff-to-ciqe) is at most 1446 bytes
for the tunnel and 1396 for inner IPv4 VXLAN; cipher/NAT overhead can reduce it.

The [prototype](https://gitlab.cee.redhat.com/datucker/evpn-on-cloud/-/blob/1c8e88873af80ea66f6b111638ca1453275cc4e2/docs/design.md)
expected live migration to fail at reduced inner MTU; 7514 owns the internet-mode
acknowledgement. Validate that expectation with CNV.

For local IPsec regression, adapt [AWS’s vendor-agnostic IKEv2 parameters](https://docs.aws.amazon.com/vpn/latest/s2svpn/cgw-dynamic-routing-examples.html)
to Linux IPsec/FRR with synthetic keys. In real AWS tests, check the
[configuration supplied for that VPN connection](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_GetVpnConnectionDeviceSampleConfiguration.html).
Exercise [initiation](https://docs.aws.amazon.com/vpn/latest/s2svpn/initiate-vpn-tunnels.html),
[dead-peer detection and rekey](https://docs.aws.amazon.com/vpn/latest/s2svpn/tunnel-configure.html),
[maintenance routing preferences (MED)](https://docs.aws.amazon.com/vpn/latest/s2svpn/routing-vpn-tunnel-updates.html),
failover and coordinated [AWS/host pre-shared-key changes](https://docs.aws.amazon.com/vpn/latest/s2svpn/modify-vpn-tunnel-options.html).
Pin the appliance, kernel, IPsec, FRR and OpenShift payloads; test reboot, FIPS and MTU/MSS/DF.
Relay loss withdraws learned EVPN routes and flushes MAC forwarding entries despite data-path bypass.
Measure flush time and forwarding outage over VPN; 7503/7515 must qualify
[graceful restart](https://docs.frrouting.org/en/latest/bgp.html#bgp-gr-support-for-l2vpn-evpn).
Reuse [OVN EVPN cases](https://github.com/openshift/ovn-kubernetes/blob/b313a0e6860449f2a4292047a495c2c28d2cd1d6/test/e2e/evpn.go)
and [OpenPERouter reflector cases](https://github.com/openperouter/openperouter/blob/4d69e363fd75b234e258bde4c4252130b50fbe62/e2etests/tests/route_reflector.go)
against EGA artifacts. Standard tunnels cap at [140k packets/second](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html);
CNV owners set migration goodput, dirty rate, concurrency and recovery. Qualify large tunnels separately.

### Cost model

[Oregon rates](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonVPC/current/us-west-2/index.json)
include one VPN, two IPv4s and attachments ([billing](https://aws.amazon.com/vpn/pricing/)).

| Fixture | Hour | 24-hour leak |
| --- | --- | --- |
| VGW, one cluster VPC | $0.06 | $1.44 |
| TGW, infra + one cluster | $0.21 | $5.04 |
| TGW, infra + two clusters | $0.26 | $6.24 |
| Large TGW, infra + one cluster | $0.76 | $18.24 |

Additional cluster/DX attachments cost $0.05/hour; [TGW processing](https://aws.amazon.com/transit-gateway/pricing/)
costs $0.02/GB entering TGW. Route Server adds $0.75/endpoint-hour; CGW IPv4 adds $0.005/hour.
A one-hour FRR fixture costs ~$0.45 with TGW or ~$0.30 with VGW; four TGW runs/day cost ~$1.79. A four-hour nightly OpenShift run costs ~$6.32 for one cluster or $11.13 for two. See the [assumptions and exclusions](#cost-assumptions).

### CI on Prow

| Lane | Gateway | VPN | Relay | OpenShift | Remaining gap |
| --- | --- | --- | --- | --- | --- |
| Current emulation | Emulated | WireGuard | Container | No | Fast regression only |
| AWS + FRR | TGW/VGW | Real, two | #23 EC2 | No | New steps/permissions; cheaper cloud proof |
| AWS + IPI | TGW/VGW | Real, two | #23 EC2 | Yes | New TGW/VPN steps/permissions; quotas/support; stock [non-metal workers](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/conf/aws/ipi-conf-aws-ref.yaml), no CNV |

Installer-provisioned infrastructure (IPI) looks closest; Jaime and CI/quality-engineering
owners choose cadence and gates. [Baremetalds](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/baremetalds/e2e/bgp-vip/ovn-bgp/evpn/verify/baremetalds-e2e-bgp-vip-ovn-bgp-evpn-verify-commands.sh)
offers OpenShift coverage with different network-interface fidelity.
The team needs a funded account, identity, secrets, DNS, quotas and regional lease
capacity. See [approval requirements](#aws-test-approvals) for Test Platform’s
identity, credential-mode and cancellation gates.

### Cost assumptions

The one-hour native-AMI FRR estimate uses an m6i.xlarge customer gateway and two t3.small relay/peer instances. At [Linux rates](https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ec2-ondemand-without-sec-sel/US%20West%20%28Oregon%29/Linux/index.json), compute costs ~$0.23 and the TGW network $0.215. The OpenShift estimate uses six m6i.xlarge instances per cluster plus the gateway and relay. Both exclude bootstrap, LB/NAT, storage, licensing, data, DX ports/partners and metal/CNV. Durations are assumptions.

### CI setup and fixtures

[IPI](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/aws/ovn/ipi-aws-ovn-workflow.yaml)
provides AWS OCP. PerfScale’s [5.0 network-workloads (14h)](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/config/openshift-eng/ocp-perfscale/openshift-eng-ocp-perfscale-main__aws-5.0-nightly-x86.yaml)
includes EVPN setup; [5.1 evpn (6h)](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/config/openshift-eng/ocp-perfscale/openshift-eng-ocp-perfscale-main__aws-5.1-nightly-x86.yaml)
omits it. [Setup](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift-qe/bgp-setup/openshift-qe-bgp-setup-commands.sh)
unmanages the Cluster Version and Network Operators (CVO/CNO) and replaces FRR;
neither proves EGA parity.
Apply [route advertisements/FRR provider](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/nw-route-advertisements-enable.adoc)
and [local gateway/global IP forwarding](https://github.com/openshift/openshift-docs/blob/4cca8fa1a141991f9252a10765fd7c297fcb6cb8/modules/procedure-enabling-bgp-evpn-primary-cudn.adoc)
with CNO still managed.

[AWS strongSwan](https://github.com/aws-samples/vpn-gateway-strongswan/blob/6c1caab6cb53c383ace6e4cc834d2c1e27ef924a/README.md)/[Libreswan-VXLAN](https://github.com/aws-samples/sample-eks-hybrid-nodes-resilience/blob/11eebf6174d3862088f19a361cab73156a874159/README.md)
fixtures provide plumbing; replace [IKEv1/Quagga](https://github.com/aws-samples/vpn-gateway-strongswan/blob/6c1caab6cb53c383ace6e4cc834d2c1e27ef924a/vpn-gateway-strongswan.yml)
and [static routing](https://github.com/aws-samples/sample-eks-hybrid-nodes-resilience/blob/11eebf6174d3862088f19a361cab73156a874159/infrastructure/cloudformation/eks-hybrid-datacenter.yaml) before ECMP qualification.
The [prototype appliance](https://gitlab.cee.redhat.com/datucker/evpn-on-cloud/-/blob/1c8e88873af80ea66f6b111638ca1453275cc4e2/docs/design.md)
is the CGW: Libreswan terminates IPsec there; underlay BGP uses AWS inside addresses.
In CI, place it in an unattached customer VPC with a [static public IP](https://docs.aws.amazon.com/vpn/latest/s2svpn/cgw-options.html)
and UDP 500/4500, without a bypass route. Also test CGW-initiated NAT-T behind NAT,
registering the NAT public IP and measuring MTU. Nested fixtures need a
[supported KVM host](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nested-virtualization.html)
and separate budget; AWS hosting omits physical WAN conditions.

### Regional leases

Align EC2_REGION, REGION and AMIs with LEASED_RESOURCE; otherwise lease only
us-west-2. Prove non-Oregon provisioning/cleanup for multi-Region leases
([provisioner](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/image-based/infra/aws/ec2/openshift-image-based-infra-aws-ec2-commands.sh),
[defaults](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/image-based/infra/aws/ec2/openshift-image-based-infra-aws-ec2-ref.yaml),
[cleanup](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/aws/deprovision/stacks/aws-deprovision-stacks-commands.sh),
[job](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/config/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main.yaml)).

### AWS test approvals

Deliver [pipeline requirements](pipeline-spec.md#clusters-and-accounts) ([how-to](https://docs.ci.openshift.org/how-tos/adding-a-cluster-profile/)):

- Provide a funded account and IAM user, the cluster-secrets bundle and an IPI
  Route53 base domain.
- Obtain TGW/VGW/VPN/CGW/EIP/IPI quotas; the default is
  [five TGWs per account per Region](https://docs.aws.amazon.com/vpc/latest/tgw/transit-gateway-quotas.html).
- Register an owned cluster-profiles-config entry and reserve a dedicated Boskos
  quota slice with regional headroom.

[Profiles expose credentials to every step](https://docs.ci.openshift.org/how-tos/adding-a-cluster-profile/),
including [PR-built ansible-test-runner](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/evpn-gateway-appliance/e2e/openshift-evpn-gateway-appliance-e2e-ref.yaml)
via CLUSTER_PROFILE_DIR.
Before the AWS canary, Test Platform must approve and demonstrate least-privilege
permissions and tag-based containment for every created identity/key and passed role
([users](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/aws/provision/iam-user/aws-provision-iam-user-commands.sh)/[roles](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/conf/aws/user-min-permissions/ipi-conf-aws-user-min-permissions-commands.sh)/[EC2](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/image-based/infra/aws/ec2/openshift-image-based-infra-aws-ec2-commands.sh)).
Use [enforced permission boundaries](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_boundaries.html)
or approved precreated roles. Choose the IPI Cloud Credential Operator (CCO) mode:
[mint](https://github.com/openshift/openshift-docs/blob/21de7e2d64fab1a65ba8ca4795e7f79591212049/modules/cco-about-default-behaviors.adoc)
([permissions](https://github.com/openshift/openshift-docs/blob/21de7e2d64fab1a65ba8ca4795e7f79591212049/modules/mint-mode-permission-requirements.adoc))
with proven user/role/key containment, or Manual/STS with user/key creation denied;
retain [Prow trust/ok-to-test gating](https://docs.prow.k8s.io/docs/life-of-a-prow-job/).
Before running an AWS lane—FRR, single-cluster IPI or two-cluster IPI—obtain Test
Platform approval for its termination grace period. It must cover interrupted-step
termination, bounded fixture cleanup first, bounded gathering and the applicable
destroys. Demonstrate cancellation cleanup before enabling the lane.

### Cancellation mechanics

Default [grace is 1h](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/core-services/prow/02_config/_config.yaml);
[IPI](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/deprovision/ipi-deprovision-chain.yaml)
permits [2h gather-extra](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/gather/extra/gather-extra-ref.yaml)
before [60m destroy](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/deprovision/deprovision/ipi-deprovision-deprovision-ref.yaml).
Journal CGW/VPN/TGW/attachment CloudFormation stacks; run
[aws-deprovision-stacks](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/aws/deprovision/stacks/aws-deprovision-stacks-commands.sh)
before [ipi-aws-post](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/ipi/aws/post/ipi-aws-post-chain.yaml).
Await attachment ENI removal before [VPC deletion](https://docs.aws.amazon.com/vpc/latest/userguide/delete-vpc.html).
Tag taggable resources; journal everything by job ID. Test Platform must confirm
TGW/VPN/CGW/EIP reapers; test partial-failure cleanup, byte caps and PSK-free artifacts.
Two-cluster CI requires [custom provision](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/cucushift/installer/rehearse/aws/cases/multi-clusters-one-phz/provision/cucushift-installer-rehearse-aws-cases-multi-clusters-one-phz-provision-commands.sh)/[sequential destroy](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/cucushift/installer/rehearse/aws/cases/multi-clusters-one-phz/deprovision/cucushift-installer-rehearse-aws-cases-multi-clusters-one-phz-deprovision-commands.sh) (prior art: one VPC).
