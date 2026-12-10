# End-to-end CI

Catch data-path regressions on an emulated fabric in every code pull request, and leave what emulation
cannot show to a small AWS canary and release qualification. Image boot, AMI import and release
gates stay in the [BIB contract](bib-configuration-spec.md#disk-validation-and-aws-lifecycle) and
the [pipeline plan](pipeline-spec.md#3-integration-gates-and-test-infrastructure).

This plan asks reviewers to approve where each test goes and in what order. Funding, enabling a
scenario in the shared job, the Jira changes and release qualification belong to the owners
named below.

## Where each thing is proved

| Where | When | Should prove | Cannot prove |
| --- | --- | --- | --- |
| Unit, Molecule and fake-AWS tests | Every PR | Refused inputs and preflights, safe reruns, AWS call order, per-appliance handoff, teardown, error paths | Real AWS or a multi-node fabric |
| Prow `e2e`: containerlab and kind on one EC2 host | Every code PR | The collection builds the EVPN fabric and transports, and traffic survives or recovers from faults | AWS gateways, OpenShift, the shipped FRR build, hardware |
| [AWS canary](#transport-canary) | On `main`, once approved | The VPN transport against real AWS | OpenShift, Direct Connect |
| [Release qualification](#release-qualification) | Periodically and before a release | OpenShift, hardware, scale, upgrade, and Direct Connect once an owner provides a circuit | — |

## Per-PR scenarios

- Each scenario runs the collection's `deploy.yml`, health check included, from the test EE, as
  AAP does, then test-collection checks. No pytest layer will be built.
- A new check joins an existing scenario unless it needs another topology or deploy
  configuration.
- One Prow job runs every scenario in turn. The four scenarios took about an hour on local labs;
  record Prow's time, and past 90 minutes split into parallel jobs instead of dropping
  scenarios. A scenario becomes merge-blocking when CI owners enable it in that job.
- Ping through faults a path should survive. Where it should recover, wait for route state, then
  require zero loss. Check forwarding in the kernel, not only in FRR. Only a single warm-up
  echo, before the sampled pings that must lose nothing, may be retried; a sampled ping never is. The job is never rerun past a flaky
  check.
- A fault test removes its fault even when it fails, then waits for every tunnel, BGP session
  and traffic path before the next check.
- A failed run keeps FRR and IPsec journals and kernel networking state, never `ip xfrm state`
  (it prints keys) or kubeconfigs; collection is best effort. A scenario must list a playbook and declare required
  inventory groups, each with a host, or the job fails, because Ansible skips a play with no hosts
  and still succeeds. A task can still be skipped by a `when` condition.
- Run `multihoming` and `ipsec` on EL10, as Prow does: current Fedora kernels reject FRR's
  multihoming forwarding entries.

The scenarios and what each must prove:

- `kind` (7695, 7513, 7508): appliance, relay and upstream OVN-Kubernetes EVPN with frr-k8s.
  Pod and on-prem host each reach the other by ping and HTTP. Two stretches, the second added on
  day 2, show the expected route targets, selected MAC/IP routes and remote VTEPs. A pod's
  broadcast reaches only its own VNI's host, and a host's arrives on the right VNI at the kind
  node. Loss during the day-2 deploy is not measured, as a rerun can rotate WireGuard keys.
- `multihoming` (7502, 7503): two appliances on one Ethernet segment, two relays and a kind
  workload. Type-1/4, DF election, LACP and BFD; recovery from appliance link and FRR loss; the
  edge MAC's kernel next hops through failover and recovery. An edge-to-pod ping loses no echoes from
  before each relay's FRR stops until it recovers, and while it is down the surviving relay still
  learns a new edge MAC, and pod-to-host pings succeed after convergence.
- `ipsec` (7500, 7502): two appliances and a Libreswan node as the Transit Gateway, with
  test-only keys that never appear in output. Both tunnels and BGP sessions per appliance.
  Losing one tunnel leaves that appliance's VTEP-sourced pings working over the other once routes
  converge, with no protodown when sampled; losing both requests it, and, with the test then dropping the access
  link, the peer carries the traffic. Teardown removes the VPC policy
  rules.
- `dx` (7501, 7708): a routed jumbo link as the Direct Connect path. 1550-byte don't-fragment
  checks pass both ways and fail on an undersized far end. During a brief uplink loss the policy
  rule for each VPC destination ends at a blackhole within a bounded wait, and traffic recovers
  afterwards. Teardown removes the routes and rules.

Some checks wait for product work:

- MTU, MSS and DF controls ([CORENET-7709](https://redhat.atlassian.net/browse/CORENET-7709)).
- On the supported FRR image, one copy of each broadcast and multicast frame on the edge, also
  after a designated-forwarder change, and none reflected
  ([CORENET-7784](https://redhat.atlassian.net/browse/CORENET-7784)).
- Relay failover on AWS, where the collection launches one relay
  ([CORENET-7503](https://redhat.atlassian.net/browse/CORENET-7503)).
- An Ethernet segment ID on every multihomed MAC, which stock FRR sometimes omits.
- Routed isolation between stretches ([open question](#open-questions)).

## Next work

Request the AWS account now, as its lead time is long. The rest is roughly in order of
value, and independent items can run in parallel. Linked branches are drafts of an item, ready to read but not yet
pull requests.

1. Pod and on-prem host traffic in `kind`, started from both ends, building on
   [#26](https://github.com/openshift/evpn-gateway-appliance/pull/26).
   Draft: [kind-host-pod](https://github.com/dfarrell07/evpn-gateway-appliance/compare/1e12cdf3...e2e/kind-host-pod).
2. The fault-cleanup, log and skipped-check rules above.
   Draft: [required-results](https://github.com/dfarrell07/evpn-gateway-appliance/compare/b126441c...e2e/required-results).
3. Move the metrics and FRR restart checks to `kind`, rerunning the host and pod probes after
   each restart, then delete `emulated`, keeping the inventory files `dx` links to.
   [#74](https://github.com/openshift/evpn-gateway-appliance/pull/74) changes the restart
   behavior these checks see and adds a BGP reset, repeated restarts and a bounded wait for
   remote VTEPs. The draft makes the deletion; hold it until `kind` covers those (it restarts FRR once on the appliance and once on the relay). Draft, stacked on item 5's: [kind-restarts](https://github.com/dfarrell07/evpn-gateway-appliance/compare/e2e/kind-day2...e2e/kind-restarts).
4. After [#49](https://github.com/openshift/evpn-gateway-appliance/pull/49) adds the second relay and kind workload: kernel
   next-hop checks in `multihoming`, and pings and a new MAC while FRR restarts on each relay.
   Draft: [multihoming-forwarding](https://github.com/dfarrell07/evpn-gateway-appliance/compare/b310c6e5...e2e/multihoming-forwarding).
5. A second stretch in `kind`, added as a day-2 change by rerunning `deploy.yml` (with
   `evpn_add_stretch` once [#80](https://github.com/openshift/evpn-gateway-appliance/pull/80)
   lands), with the first still passing traffic afterwards. Reuse the route and MAC checks of
   [#61](https://github.com/openshift/evpn-gateway-appliance/pull/61), without its test-only
   firewall drops. The draft changes one shipped task: the health check waits up to 60 s per
   stretch for a remote VTEP. Draft, stacked on item 1's: [kind-day2](https://github.com/dfarrell07/evpn-gateway-appliance/compare/e2e/kind-host-pod...e2e/kind-day2).
6. The missing failure cases. With [#52](https://github.com/openshift/evpn-gateway-appliance/pull/52)'s `ipsec` merged: one lost
   tunnel there, and fake-AWS tests for VPN provisioning, retry over a leftover customer gateway,
   rerun refusal, per-appliance handoff and teardown. After [#57](https://github.com/openshift/evpn-gateway-appliance/pull/57)
   adds `dx`: an undersized far end and a brief uplink loss. A reliable `ipsec` teardown also
   needs [the multihoming teardown fix](https://github.com/dfarrell07/evpn-gateway-appliance/compare/b126441c...fix-mh-teardown-frr);
   without it FRR's `mgmtd` sometimes aborts there.
   Drafts: [ipsec-single-tunnel](https://github.com/dfarrell07/evpn-gateway-appliance/compare/4ae5b265...e2e/ipsec-single-tunnel), [vpn-offline](https://github.com/dfarrell07/evpn-gateway-appliance/compare/4ae5b265...e2e/vpn-offline),
   [dx-faults](https://github.com/dfarrell07/evpn-gateway-appliance/compare/bc652132...e2e/dx-faults).

Each draft sits on the branch it extends, so they do not combine as they are. The main
adjustments: scenario definitions that declare their required inventory groups; the `multihoming`
topology and relay addressing following `dx`'s, with VXLAN through the simulated Transit Gateway
and relays addressed by `private_ip`; the kind nodes' `breth0` bridge at MTU 8500 for
`multihoming`'s Direct Connect health check, whose probe is 1550 bytes; and the VPN fixture
selecting both return routes and answering #57's Direct Connect attachment lookup.
[e2e/integration](https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/integration)
is every draft combined with them, as of their earlier heads; `dx`, `ipsec`, `multihoming` and
`kind` each passed on it at those heads. Later fixes were tested on their own drafts.

## Transport canary

- The collection's Transit Gateway, VPCs and relay, a Site-to-Site VPN to an EC2 customer gateway
  behind NAT, and a standalone workload VTEP.
- The relay, customer gateway and workload need the appliance's FRR service, which the stock AMI
  lacks. Until an appliance AMI exists, a test fixture installs it.
- Every run checks both tunnels and their negotiated algorithms, underlay and EVPN BGP, prefix
  filters, AWS telemetry and VXLAN traffic that bypasses the relay. A rerun must refuse the
  existing VPN before creating anything. Once
  [#81](https://github.com/openshift/evpn-gateway-appliance/pull/81) lands, a network-only rerun
  must change nothing and duplicate no VPC or subnet. Teardown leaves no VPN, customer gateway or
  Elastic IP.
- A periodic adds faults under traffic, with thresholds for the canary's owner to set: forced
  IKE and Child SA rekeys lose nothing, replacing the tunnel that carries traffic moves it to
  the other within a proposed 45 s (30 s BGP hold time plus margin), and stopping the relay
  leaves both tunnels up and recovers when it returns.
- It runs on `main`, at the cadence CI owners approve, once Test Platform approves identity
  containment and cancellation cleanup. Runs on trusted authors' PRs
  ([proposed on #42](https://github.com/openshift/evpn-gateway-appliance/pull/42#discussion_r4616321441))
  follow only if Test Platform accepts PR code holding the account's credentials, and only at
  [revisions approved outside PR code](ci-bootstrap-spec.md#credential-boundary).

It needs one [Test Platform request](https://github.com/openshift/evpn-gateway-appliance/pull/42#discussion_r4616321409),
under decision 11:

- A funded AWS account used only by these lanes, because VPN readback returns pre-shared keys and
  cannot be scoped by tag.
- A [cluster profile](https://docs.ci.openshift.org/how-tos/adding-a-cluster-profile/) restricted
  to this repository, cleanup that survives cancellation, and a budget alarm.
- For qualification later: a separate installer profile, a Route53 domain and quota.

## Release qualification

Each result names the [candidate](pipeline-spec.md#candidate-snapshot) it tested and follows the
[OCP lane contract](pipeline-spec.md#ocp-qualification-lanes). OpenShift EVPN is supported only
on bare metal, so AWS results are evidence, not support, until decision 18 says otherwise.

| Environment | Must show | Jira |
| --- | --- | --- |
| OpenShift native EVPN on AWS, over a real VPN | VXLAN directly between appliances and nodes, several VNIs and day-2, reduced MTU, MAC mobility and rollback under traffic, a second cluster with its own ASN and isolation from the first, CUDN deletion and recreation, failure recovery with latency and throughput during reconvergence, scheduled IKE rekeys, [OCP updates](pipeline-spec.md#ocp-update-paths) | 7512–7514, 7516–7519 |
| Direct Connect, hosted transit VIFs | 1500-byte workload traffic, VIF failover | 7516, 7519, 7520, 7708 |
| On-prem hardware ([CORENET-7774](https://redhat.atlassian.net/browse/CORENET-7774)) | Trunk and VMware settings, cable pull, power loss, NICs honoring protodown | 7502, 7520 |
| Scale | Broadcast-storm containment, convergence at 100, 500 and 1000 MACs (with `bgp.max_prefix` raised above its 1000 default), WireGuard relay limit | 7519, 7520 |
| Two bootc VMs | Serial upgrade, automatic rollback after failed validation, FIPS mode and the hardening criteria ([#62](https://github.com/openshift/evpn-gateway-appliance/pull/62) adds serial upgrade and rollback) | 7510, 7511, 7708 |

## Open questions

Proposals until [kickoff-decisions.md](kickoff-decisions.md#decisions-at-a-glance) records an
owner, date and link.

| Question | Proposal | Decides |
| --- | --- | --- |
| Who owns the canary? Decision 20 puts it outside 7500, and no one is assigned | A canary story under 7498, with one named engineer | 7498 owner |
| Should the appliance route between stretches? It does today, so VNIs are isolated only at layer 2 | No: block forwarding between stretch subnets | 7498 owner, PM, Architecture |
| Who funds a real Direct Connect circuit? | No one for CI, which uses the `dx` emulation. Release qualification runs it when an owner provides a circuit | Decision 11 owners, 7708 owner |
| 7695 asks for a lane independent of containerlab; this plan uses the shared `kind` scenario | Change the criterion | 7695 assignee |

## Jira changes

Proposed for when this plan merges. None is made yet; reread each issue before editing it, and
its owner may decline.

New issues under 7498:

| Title | Acceptance criteria |
| --- | --- |
| Complete per-PR end-to-end coverage (story) | [Next work](#next-work) items 1–6 are on `main` and the e2e job passes every scenario |
| Run the AWS VPN canary (story, one named engineer) | The Test Platform request is filed; every run and periodic check in [Transport canary](#transport-canary) passes on `main`; teardown leaves no VPN, customer gateway or Elastic IP |
| Multihomed MACs can be advertised without their Ethernet segment ID (bug) | A MAC learned before FRR attaches the segment still carries its ID; `multihoming` checks it |
| Support a second workload cluster (story, blocks 7517) | Peer discovery, the relay and the appliance's route targets handle two clusters |

Existing issues:

| Issue | Change |
| --- | --- |
| 7695 | Replace "independent from the containerlab lane" with "runs in the e2e job's `kind` scenario" |
| 7500 | Move the last sentence of AC5 and the AWS-lane sentence of AC6 to the canary story, as decision 20 records. Keep the Child SA, underlay BGP, relay EVPN and telemetry checks in AC5, and the credential-free emulated `ipsec` scenario in AC6 |
| 7501 | Require transit VIFs, not private VIFs: the design attaches through a Transit Gateway. Say that the deploy run's tunnel checks prove UDP reachability, with no earlier probe, as [decision 22](kickoff-decisions.md#decisions-at-a-glance) records |
| 7502 | Move duplicate and reflected broadcast and multicast to 7784, which covers only those, and power loss, cable pull and protodown recovery to 7520. Keep unknown unicast, MAC re-advertisement and FRR-crash recovery here |
| 7508, 7513 | On closed 7508, link the per-PR two-VNI proof to the coverage story and internet MTU and MSS to 7709. On 7513, verify on-link isolation and day-2 addition on native OCP; leave routed traffic open until the isolation question is decided |
| 7512 | Add an approved OCP update with the fabric connected and traffic running: record the before and after payloads, route recovery, isolation and workload continuity |
| 7708 | Add a description and criteria: transport-selected DX on a jumbo-capable transit VIF, 1500-byte workload traffic, VIF failover, scheduled VPN rekeys, and 7511's hardening and FIPS results. 7500 owns the VPN lifecycle. Link the environment to 7516, 7519 and 7520; real-circuit qualification waits for an owner under decision 11 |
| 7709 | Add criteria: per PR, both MTU modes, with the inner MTU, inner MSS in each direction, outer VXLAN DF and oversized UDP dropped, not fragmented. Mark it as blocking 7514. 7508 closed without these |
| 7763 | Link it from the coverage story: `multihoming` exercises DF handover and checks the series and alert once their producer and rule land |
| 7774 | Provide a bonded appliance pair whose NICs drop the access link on protodown, with a cable to pull and a power switch, linked to 7520. Check that a network-only rerun changes nothing, that a full IPsec provisioning rerun refuses before changing anything, and that switching transport goes through teardown and reprovisioning |
