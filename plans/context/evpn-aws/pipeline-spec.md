# EVPN Gateway Appliance (EGA) — CI/CD implementation and release plan

Deliver a tested, traceable bootable container (bootc) image, on-premises disks, an
Amazon Machine Image (AMI) and the collection. Source CI
can proceed independently. The emulated EVPN lane is shipped; explicit assertions remain to add. Settle Konflux product home, cluster and canary inputs (decisions 7–9;
the canary is the first trial build). Approve payloads (10) and assign standalone and
EVPN metrics work (16). Start approvals for the product name (2), AMI channel (13),
stage setup (14), collection publisher and destination (15), and product identity,
including the Engineering ID (17). Production requires AWS and OCP support authorization
(18; proposed owners: PM, Architecture and QE), evidence for the exact candidate, and
Security, QE and PM sign-off. Successful AWS testing doesn’t establish support.
Jira criteria remain requirements; decisions need an accountable owner, date and evidence
in [kickoff-decisions.md](kickoff-decisions.md).

Green CI can omit required tests. Qualify the [exact compatible set](#candidate-snapshot)
and verify [customer access](#customer-readback). The credential-free emulated topology
currently runs through a Prow step that receives AWS keys
([execution risk](#test-infrastructure-and-credentials)).

Source-CI boundaries and delivery contracts were reviewed on 2026-10-15; Jira coverage
dates to 2026-10-08. This plan and linked contracts propose implementation, release design and evidence. [Source evidence](source-evidence.md) records
sources, revisions, Jira findings and verification limits.

## Outcome and ownership

Deliver the bootc image as the registry update source, on-prem disks
(qcow2 for CORENET-7506 and CORENET-7522; vmdk or ova if vSphere is supported), an AMI,
and the collection. Jira CORENET-7499 names `redhat.evpn_migration`; the 2026-10-02 review directs
`network.evpn_gateway`, with ownership and publication approval pending. Include versioned
dashboards, alerts, deployment and lifecycle docs and support boundaries.

CORENET-7506 and CORENET-7522 require an AMI from bootc-image-builder’s (BIB) raw disk
through an approved AWS workflow.
Its customer channel and RHEL entitlement remain open ([decision](kickoff-decisions.md)).
Converting customer RHEL with `bootc install to-existing-root` is a test convenience,
not that deliverable unless Jira changes.

The public [repository](https://github.com/openshift/evpn-gateway-appliance), created 2026-09-28 (DPP-22292),
belongs to OpenShift Core Networking. It establishes GitHub,
merges through Prow and Tide, optional owner-requested Actions and a public Konflux cluster for a team tenant.
Proposed owners are releng for delivery mechanisms in CORENET-7505, CORENET-7506,
CORENET-7667 and CORENET-7522; Networking for behavior and topology; and QE for qualification.
Their evidence gates production,
while unrelated source CI proceeds.

The [decision index](kickoff-decisions.md#decisions-at-a-glance) records these open inputs.
These owners are proposed; review directions need accountable approval.

| Input and deadline | Proposed owners |
| --- | --- |
| 7–9: product home, cluster, canary; Gate B | PM / Engineering / ART (7); Engineering / Konflux platform / releng (8); Engineering / Konflux platform (9) |
| 10: payload/base/package inputs; Gate B. 16: standalone exporter/EVPN series; before metrics qualification | Networking / PM / Product Security (10); Networking / CORENET-7504 owner (16) |
| 2: name/architecture approvals; start now. 17: Engineering ID before stage; remaining identity before production | PM / Product Security / releng |
| 5: collection-name/publication approval; remaining shape/class/scope/layout | Architecture / AAP content |
| 13: AMI channel/entitlement; before stage | PM / cloud publishing / releng |
| 14: stage objects/released-AMI lookup; before stage | Releng / channel owners / Architecture |
| 15: collection publisher/destination; before stage | PM / AAP content / releng |

[CORENET-7498](https://redhat.atlassian.net/browse/CORENET-7498) requires Direct Connect
(DX) and Site-to-Site VPN; WireGuard is for development and testing only. Remove legacy
`evpn_cloud_workload` from production; separate emulation and harnesses from collection
content (CORENET-7515). Terraform remains lab scaffolding. Confirm shipped AWS provisioning roles;
the source intends Ansible. A shipped execution environment (EE) is optional and cannot
replace the collection. Parent [OCPSTRAT-3413](https://redhat.atlassian.net/browse/OCPSTRAT-3413)
requires L2 and feasible L3: qualify L2 first and decide whether to include or defer L3.

## Sequence: only block work on inputs it needs

| Gate | Inputs needed | Exit evidence |
| --- | --- | --- |
| A — source CI | Prow verify/tools, reviewed imports for product checks. | Planning, public-safety, YAML, Markdown, collection checks; add helper/Dockerfile lint, then image checks when source lands ([queue](ci-source.md#queue)). |
| B — non-releasing Konflux builds | Source access, tenant/cluster/RBAC, approved images/packages, multi-platform-controller (MPC) capacity for privileged-nested bootc/rootful disks. | Prove bootc/provenance, then disk canaries, digest nudge, boot tests, target policy. |
| C-stage — trial publication | Approved stage destinations, credentials, product metadata/Engineering ID, applicable ECP/RP/RPA objects. | Prove stage container/download/AMI/collection install/launch. |
| C-prod — supported release | Approved matrix/AWS-OCP support, candidate, production destinations/listings, Security/QE/PM sign-off. | Publish candidate; verify customer paths, rollback, operational handoff. |

Source CI needs no tenant, cloud credentials or channel. Before importing images, remove baked
access, private or generated material and unsafe inputs ([audit](source-audit.md#0-public-import)).
Feature completeness, HA qualification, final Marketplace IDs and parent deployment-matrix
choices gate production, not a build canary. During onboarding choose
[registry visibility](https://konflux-ci.dev/docs/building/imagerepository/), label development
artifacts unsupported and apply Red Hat redistribution rules to entitled RHEL content.

Before stage publication, approve inputs and create the EnterpriseContractPolicy (ECP),
ReleasePlanAdmission (RPA) and matching ReleasePlan (RP). Konflux release data (KRD) validates ECP references;
submit related managed objects together and tenant changes separately. Validate stage before
production. KRD derives Common Platform Enumeration (CPE) and product stream from the tenant prodsec template;
ProdSec product-definitions checks apply to production RPAs, excluding stage. Even stage rh-advisories
requires release-note fields and an Engineering ID. Start official-name approval first
([lead times](productization.md)). Delivery repositories originate in production Pyxis and
sync daily to stage ([identity](source-evidence.md#10-production-identity-precedents)).
Marketplace’s approved cloudMarketplacesPrePush can supply private stage AMIs for production
listing IDs; don’t await final IDs (RHELOPC-2351, RHELOPC-2331 and RHELOPC-2327; merged xKS RPA).
Use [recorded inputs](kickoff-decisions.md); never guess names, CPEs, registry paths,
entitlement secrets or policy exceptions.

## Artifact graph and candidate integrity

```text
reviewed source ──► bootc digest ──► digest-update commit ──► qcow2 digest
       │                     └───► digest-update commit ──► raw digest ──► test AMI
       └────────► collection build + MANIFEST.json digest
                                     │
           exact compatible set ─────┴──► required candidate tests ──► channel releases
```

Start with one bootc Component; add qcow2, raw disks for AMIs and approved vSphere derivatives
after packaging trials. Bind the collection by its MANIFEST digest and verified
[content chain](ci-bootstrap-spec.md#collection-content-integrity); it need not be a Component.
Eight Components, overlays, exporter images and EEs aren’t defaults. FRR, node-exporter and frr-k8s metrics are payload dependencies, not default EVPN builds (CORENET-7505).
For CORENET-7522’s runtime-container publication, record approved customer image references, digests,
and distribution and maintenance owners; reuse approved distribution and verify customer readback.

### Disk formats and the collection

CORENET-7523’s environments determine formats. The design places appliances on VMware with NSX;
CORENET-7506 and CORENET-7522 name qcow2 and AMI. build-vm-image 0.3 emits vmdk and ova; Portal builds vmdk.
Add approved derivatives; qcow2 doesn’t satisfy vSphere delivery. Keep AWS delivery separable;
Azure and GCP are out of scope (CORENET-7498) and cannot delay it
([precedents](prior-art.md#cross-cloud-delivery-precedents)).

Name each collection release’s qualified appliance release. The AWS role currently
chooses the newest CentOS Stream 9 when router_ami is empty
([audit](source-audit.md#2-floating-image-references)). Resolve released per-region IDs or
Marketplace product and version and pin bootc updates. Production IDs exist after publication:
publish the collection last with the map, or resolve at runtime. Stage-test either path.

### Konflux resource model

Use checked Portal and KRD Applications; confirm deployment. ComponentGroups
and NudgeConfig migration (STONEINTG-1381 and STONEINTG-1787), plus Snapshot UI and release
gates for the new model (STONEINTG-1789 and STONEINTG-1793), require proof of the deployed
build → Snapshot → test → release sequence; custom resource definitions (CRDs) alone don’t prove rollout. Each maintained line needs qualified
branch builds, nudges and stage publication, with an approved source-to-product-version mapping
([branch checks](ci-bootstrap-spec.md#konflux-implementation-checks)).

### Inputs and updates

Declare inputs natively in Containerfiles, BIB wrappers and release references; retain one
resolved build record, without an additional inventory or converter. Track versions and digests;
CORENET-7505 permits tags or digests, but only digests fix images. Synchronize RPM locks and prefetch with
base updates, including native nudges, and record installed versions; FROM doesn’t freeze
repositories. Prove hermetic PR and push bootc builds. Qualify BIB’s networked pulls and tool
installation, inputs, egress and [policy](bib-configuration-spec.md#enterprise-contract-and-package-access)
separately. Assign update owners for the base, BIB, tasks, tools, payload and collection. Exercise
a dependency or CVE rebuild across the graph. Prove updater discovery of custom resolver,
script and BIB references; disabled disk MintMaker must not strand updates.

### Nudging

Native nudging opens dependency PRs after successful push builds, without proving bootc IntegrationTestScenario (ITS) success.
Construct candidates through nudges, then require source and derivative evidence.
Start build-service with build-nudges-ref; approved integration-service uses NudgeConfig
with `immediate` nudging. Qualify controller deployment separately from ComponentGroup migration
([history](source-evidence.md#nudge-controller-migration-history)). Verify ownership before
changes: the API accepts validated edges, but the implementation skips them and ignores
gatingGroup ([evidence](source-evidence.md#1-candidate-construction-and-qualification-are-separate)).
Coalesce derivative PRs with the common-branch annotation; build-nudge-files controls
rewrites and Pipelines-as-Code (PaC) Common Expression Language (CEL) filters control builds. Prevent disk-only updates rebuilding bootc in a loop,
as BGP Cloud Connector ([BGP CC](https://github.com/openshift/bgp-cloud-connector/blob/4e507d5d49/.tekton/bgp-cloud-connector-operator-push.yaml))
does by skipping digest-script-only, `bundle/` and `catalog/` pushes.
Verify updates to both wrappers, their builds and the digests they consume. Detect stranded branches and PRs,
assign recovery owners and test repeat updates on reused branches; GitLab auto-merge left
branches that blocked nudges in KONFLUX-15909.

### Candidate Snapshot

Automatic Snapshots combine the new Component with Global Candidate List entries;
they can pair new bootc with old disks or one derivative
([behavior](https://konflux-ci.dev/docs/testing/integration/snapshots/)).
Associate verified runs and attestations with their Snapshots. Use the UID and
`pipelinesascode.tekton.dev/sha`, never the newest timestamps (KONFLUX-16041).
Bound signing and Snapshot waits; quota or admission failures can leave green builds without Snapshots
(KONFLUX-13079). Recover verified outputs or rebuild, then qualify.

Reject missing or incompatible Components. Construction can omit Components on first builds or before promotion,
those lacking Git source or valid digests, and racing builds. It records
only `test.appstudio.openshift.io/create-snapshot-status`. Check the expected set.
Bind both disks’ inputs to the bootc digest, resolving indexes and platform children
([checks](bib-configuration-spec.md#verified-task-baseline)); stock provenance has no
dedicated bootc-input result. Nudge commits can differ, so don’t require identical SHAs.
Test the collection with the disks; record its commit and MANIFEST digest.
Snapshot source identifies it only in shared repositories; separate repositories need that
input or a carrier Component.

Use native [jq](https://jqlang.org/manual/#invoking-jq) and the
[local illustration](source-evidence.md#candidate-component-set-jq-probe), without a new
parser or schema service. Its exact-set and digest-suffix checks don’t prove valid registry references,
trusted evidence, disk binding or deployed enforcement.

### Evidence and retention

Retain source and nudge commits; bootc and disk index and child digests; companion
source-container digests; collection version, archive checksum and verified manifest;
payload inventory; BIB and configuration hashes; task bundles; resolved policy and data;
Snapshot namespace, name and UID; test revisions and results; publication records; and
AMI account and region IDs with the backing-disk checksum. Retain these
beyond PR registry expiry and garbage collection.

Protect candidates during qualification and approval with
`test.appstudio.openshift.io/keep-snapshot` set to true or an approved Go duration
(for example 720h from creation). Assign owners for expiry and removal. GC retains roughly 640 push and 70 PR Snapshots
per tenant (quota 1024) by count, not age, plus the five latest unreleased
push Snapshots per Component. Busy nudges can delete unprotected candidates in 1–2 days.
Invalid durations leave them unprotected; protected CRs count against limits and protect
no blobs, signatures or run evidence.

Release protection ends when KubeArchive removes the Release: five days by default,
at most 30 via releaseGracePeriodDays. Set it deliberately; retrieve older records through
KubeArchive and recreate candidates from the bill of materials
([retention](https://konflux-ci.dev/docs/releasing/create-release-plan/)).
With execution-site owners, prove independent retrieval of build, test and publisher
evidence after pruning. Reuse records; export only necessary qualification and recovery logs.
Define readers and sanitization per destination. Preserve useful public identities, counts
and diagnostics; restrict customer and lab material and prove complete, safe forge reporting
([CI contract](ci-bootstrap-spec.md#evidence-visibility)).

Releasable images must omit quay.expires-after, including never. Preserve release and upgrade
baselines after Component or tenant retirement: ImageRepository deletion can remove Quay
repositories without expiry labels. Approve durable storage or owned preservation; prove
retrieval and verification after build credentials disappear. Include AMI-recreation raw disks,
released collection tarballs, source containers and signed metadata; customer raw downloads
are optional ([Snapshot GC](https://konflux-ci.dev/docs/testing/integration/snapshots/#quotas-and-garbage-collection),
[deletion](https://konflux-ci.dev/docs/building/deleting/)).

## 1. Source and collection CI

Follow the [source queue](ci-source.md#queue) and [bootstrap sequence](ci-bootstrap-spec.md#later-sequence)
for independent Make checks, role tests, native builds and updates. They define tools,
pins and runner qualification; preserve coverage until parity. Role tests need reviewed inputs and
runners, without destination approval; local builds need no tenant. Konflux still needs Gate B
provenance and a software bill of materials (SBOM), and publication needs supported Ansible and AAP checks.
Extend one Molecule scenario to every shipped role (CORENET-7667). Reuse role validation and
preflight to reject invalid network or transport inputs before mutation.
Run normal checks unprivileged; dedicate systemd, kernel, VM, cloud and physical test capacity.
Fix [audit findings](source-audit.md) at their gates. Verify [source checks](ci-source.md#how-to-add-a-check);
runner, context, trigger or status changes need failing-run Tide proof.

Keep collection CI independent. Choose [publisher/destination 15](kickoff-decisions.md),
with optional owner-enabled SHA-pinned release_ah.yaml (PCO-1330), AAP Zuul or trusted native
publishing ([precedents](prior-art.md#collection-publication-precedents)).
Require tested manifest identity, restricted credentials and approval
([contract](ci-bootstrap-spec.md#collection-and-ee-artifacts)); Actions is optional.
Disposable CORENET-7509 AAP’s private Hub can serve CORENET-7499’s interim internal Hub
(task breakdown §1.5.16) as an unsupported trial destination. Use a carrier only for Snapshot inclusion; a shipped
EE remains optional.
For CORENET-7667, agree with AAP on Hub or Galaxy approval, content class, support,
namespace, importer, signing and approval.
Role-only content is directed toward validated content without support requirements;
certified content excludes community dependencies ([guidance](https://access.redhat.com/articles/4916901)).
Prototype community.aws usage and reviewed actual and declared imports determine class.
CDN and RPM delivery need separate scope; all publishers need trial, approval and signature proof.
Native Konflux publication remains unfinished (KONFLUX-5470).

## 2. Bootc and disk builds

### Runtime payload (CORENET-7505)

CORENET-7505 requires approved upstream FRR and node-exporter images, the frr-k8s metrics binary,
Ansible health checks without another container, and pinned images. The
[image history](source-evidence.md#payload-image-history) explains the OCP mismatch:
community images lack Red Hat builds and security tracking and need PM and Product Security
exceptions. Every supportable option needs PM to correct Jira.

| Option | Payload and consequences |
| --- | --- |
| A — OCP images | Digest-pinned openshift4/frr-rhel9, or openshift5 for published 5.x, with its frr-metrics; only 4.22 currently works standalone. Follows container design; reuses OCP distribution for CORENET-7522. Approve support outside clusters. OpenShift CPE binds fixes to OCP z-streams. Qualify runtime pulls/logically bound images. |
| B — RHEL package | systemd-managed frr10 on RHEL 9.8+ or frr on RHEL 10; digest-pinned 4.22 metrics or frr-k8s source built with Red Hat Go FIPS settings. RHEL errata/support, hermetic builds and bootc rollback cover FRR without a container/pull. RHEL 9.7 lacks frr10; 9.6 EUS delivery is open. RHEL 9 frr10 retires November 2030. |
| C — community | Use source images and quay.io/metallb/frr-k8s only with an exception. |

Networking’s 2026-10-01 review of PR #2 directs A with standalone operation and EVPN metrics changes;
accountable ownership, PM and Product Security approval, and CORENET-7505’s wording correction remain
pending ([record](kickoff-decisions.md#already-settled)). Targeting 5.1 needs
`openshift5/frr-rhel9`, absent from Pyxis on 2026-10-01; openshift4 was published.
Preserve FIPS compatibility. Node-exporter’s source, RHEL base and package access remain open.

Qualify FIPS against the selected build ([compiler/scanner observations](source-evidence.md#payload-compiler-and-scanner-observations),
[payload evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs)).
Node-exporter has no RHEL package; ose-prometheus-node-exporter-rhel9 is OCP’s Red Hat build.
Pin native inputs, retain resolved evidence and verify binary architecture per platform.

Follow the [Containerfile contract](containerfile-refactor-spec.md) for approved inputs,
RPM locks and prefetch, hermetic builds, filesystem lint, labels and policy, source publication and
lifecycle. Source archives must include publishable inputs for shipped platforms, payloads and submodules. Prove service management, reboot and retained-state upgrades; begin a non-releasing
canary and justify policy exceptions.

Follow [BIB](bib-configuration-spec.md) for wrappers, TOML and tasks, approved bundles,
platform maps, substantive, trusted SBOMs and source binding. Build disks with the customer update
origin; origin or customization rebuilds create new candidates. Qualify persistent registry
authentication and signature trust through install, switch, serial HA upgrade and rollback,
retaining configuration and payload. Keep stage trust and credentials on disposable hosts.

Compare RHEL AI MAPT and cloud-importer, and xKS Testing Farm and tmt against size, storage,
network and identity needs; helper VMs and multi-region replication are optional.
Extract the OCI platform and layer, reuse only ledger-matching imports and launch that AMI ID.
Prove access, booted identity, health, persistence and reboot, including after harness dependency
installation ([backend](bib-configuration-spec.md#disk-validation-and-aws-lifecycle)).
Names and SHAs are insufficient. Frequent relay and interoperability runs may convert package-mode RHEL 9.6+ or 10
AWS instances with system-reinstall-bootc, wrapping bootc install to-existing-root
([procedure](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_image_mode_for_rhel_to_build_deploy_and_manage_operating_systems/deploying-the-rhel-bootc-images));
CI may call the wrapped command directly. Release qualification still boots the imported customer AMI.

## 3. Integration gates and test infrastructure

### Metrics (CORENET-7499/7504)

CORENET-7499 replaces frr_exporter with frr-metrics. Upstream frr-k8s 20c36775 has collectors
for BGP and BFD:

- **Interfaces and services.** Node-exporter 1.12.1’s default
  [netclass](https://github.com/prometheus/node_exporter/blob/6044da783597cc3b57aef7580ddcdcff58a4ee99/collector/netclass_linux.go)
  reports node_network_up, carrier and carrier changes for all devices, including VLAN, bridge, VXLAN and WireGuard;
  netdev supplies traffic counters. Enable systemd, disabled by default, for service state.
  node_network_up=0 includes “unknown,” which can carry traffic
  ([kernel](https://docs.kernel.org/networking/operstates.html)). Optional xfrm, also disabled by default, reports
  aggregate IPsec errors, not per-tunnel state. Use AWS CloudWatch TunnelState for VPN;
  choose an appliance source such as an ipsec-status textfile.
- **BGP and BFD.** Metrics provide session state per peer and virtual routing and forwarding instance (VRF), plus counters for
  updates, keepalives and notifications. Updates approximate churn, not route additions
  or withdrawals; qualify dashboard meaning. BFD supplies control and echo packets and
  up and down events.
- **Prefixes.** Sent and accepted counts sum all neighbor address families
  ([parser](https://github.com/metallb/frr-k8s/blob/20c36775/internal/frr/parse.go)).
  OCP 4.22 and 5.1 behave likewise, labeling only peer and VRF; mixed IPv4, IPv6 and EVPN sessions
  cannot yield separate EVPN counts.
- **EVPN.** Learning of virtual network identifiers (VNIs) and MACs, and alerts for VXLAN tunnel endpoints (VTEPs)
  and designated forwarders (DFs), lack sources; the legacy L2VPN collector had them.
- **DX and VPN.** CloudWatch [AWS/DX](https://docs.aws.amazon.com/directconnect/latest/UserGuide/monitoring-cloudwatch.html)
  and [AWS/VPN](https://docs.aws.amazon.com/vpn/latest/s2svpn/monitoring-cloudwatch-vpn.html)
  provide state, traffic and rates, including TunnelState. Choose a latency measurement source.
- **OCP.** ovnkube_clustermanager_cluster_user_defined_networks gains transport; cluster user-defined network (CUDN) and
  RouteAdvertisements condition metrics are planned ([CORENET-6581](https://redhat.atlassian.net/browse/CORENET-6581),
  Code Review). Confirm selected-release names and parity between OpenShift and upstream collectors.

Checked 4.22 works standalone; later checked builds require Kubernetes and cannot serve
the 5.1 appliance unchanged ([startup evidence](source-evidence.md#exporter-standalone-startup-behavior)).
The 2026-10-01 standalone direction lacks an owner and approvals; upstream versus maintained
OCP patch remains open. Interim options are 4.22, optional authentication via upstream or a patch,
or node-exporter textfiles. Obtain owner approval, qualify standalone behavior and
configure binding, TLS and authentication; flags and defaults vary.

Before targeting new EVPN series, confirm source, series and implementation owner (16).
Textfiles can expose vtysh JSON or bridge-fdb counts or ipsec-status tunnel state without a
container; upstream collectors are another option. Agree producer ownership, a metric
contract and maintenance with the CORENET-7504 owner. Use FRR and bridge diagnostics during early
role and build work; metrics choices don’t block source CI.

When rules exist, pin `promtool check rules --lint-fatal` and
[promtool test rules](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)
for healthy, firing, recovery and missing-series cases. Empty healthy alerts are valid.
On the candidate, verify enabled-feature series and labels and controlled dashboard states.
Static tests prove neither live scraping nor notifications. Custom PromQL parsers and frameworks are unnecessary; qualify tools, runtime and
consumers in later rule PRs.

### Required tests and contexts

#### Result integrity

A green Snapshot doesn’t prove required tests ran. AppStudioTestSucceeded counts
non-optional, context-matching IntegrationTestScenarios (ITSs); with none, including
deleted, misnamed or filtered scenarios, it is True. Check every expected scenario.
Test Tasks must emit valid TEST_OUTPUT; PipelineRun-only results are insufficient.
The controller can pass absent or skipped results. Enforce task and assertion coverage;
reject missing evidence and infrastructure failures. Define allowed warnings, which pass
in Konflux. Require each named prerequisite to exist and finish acceptably; completion
alone is insufficient ([helper evidence](source-evidence.md#2-green-status-is-not-complete-release-evidence)).

#### Context matching ([semantics](https://konflux-ci.dev/docs/testing/integration/choosing-contexts/))

`component_<name>` matches that Component’s PR and push builds; contexts are OR, not AND,
and exclude arbitrary manual Snapshots. Use component PR feedback plus a required push
candidate suite, which also covers ordinary manual Snapshots without PaC event or PR labels.
Check completeness before costly tests. Strict application-context consistency would reject
bootc PRs with old disks and block the merge needed for nudging. No staging ITS context exists.

#### The candidate sequence ([controller order](source-evidence.md#1-candidate-construction-and-qualification-are-separate))

1. Bootc PR group Snapshots lack derivatives; a nudge PR rebuilding both disks supplies
   a complete group for pre-merge checks.
2. Merged-nudge push builds update the Global Candidate List before Snapshot creation;
   the last disk’s Snapshot normally holds new bootc and both disks. Qualify it.
3. Reject earlier incomplete push Snapshots. If failing every bootc merge would mislead,
   report SKIPPED, which release preflight must also reject.
4. Build a manual Snapshot only without a complete push candidate, including races or missing
   Snapshots; run identical required tests. Override Snapshots also change the Global
   Candidate List; don’t use them merely to select a release.

Prove this sequence before blocking merges. With Applications, put consistency and policy
preflight checks before provisioning in every costly pipeline. Approved ComponentGroups may use
testGraph with failFast:true on gating dependencies. Prove context matching; absent or filtered
parents are omitted. Select the complete candidate regardless of triggering Component
([ordering](https://konflux-ci.dev/docs/testing/integration/order/)).

### Test infrastructure and credentials

Before tests block, prove infrastructure changes use intended Pipeline and Task revisions.
Record resolved identities; use approved immutable revisions for release tests
([canary](ci-bootstrap-spec.md#konflux-implementation-checks)).
Approve source and pipelines and bound AWS and lab permissions outside contributor code.
Prefer Konflux OIDC → AWS STS federation over static keys
([contract](bib-configuration-spec.md#disk-validation-and-aws-lifecycle));
keep publishing credentials in release workflows.

Retain diagnostics before teardown. Identify resources, evidence and leases by PipelineRun UID.
Make retries idempotent, isolate concurrent attempts and exclusively lease shared labs.
Match accepted attempts to Snapshot scenario references. Test duplicates, cancellation and
deterministic subnets (CORENET-7120). Reuse durable backend records, cleanup and an owned
scheduled reaper protecting active runs and releases. A run artifact can serve as the ledger without a
new database or account-wide cleanup service. Monitor owned leftovers and
prove [retention/expiry/deletion](bib-configuration-spec.md#disk-validation-and-aws-lifecycle).

CORENET-7508’s emulation needs no AWS or lab identity, but Prow’s openshift-org-aws VM profile mounts
keys into every step, including the PR-built CI image. [release#87688](https://github.com/openshift/release/pull/87688), merged 2026-10-29,
wires `ci/prow/e2e` through `run_remote.sh` on EC2’s openshift-image-based-infra-aws-ec2 chain
([procedures](source-evidence.md#emulated-evpn-runner-procedures)); entry points remain
portable across Prow and hosted VMs.

### Required gates

**Source and API (CORENET-7499, CORENET-7501, CORENET-7667): prove deployment and input handling.**

- Check packaging and every shipped role; prove idempotent deployment and teardown and rejection
  before mutation.
- Qualify real trunks and VMware where supported.

**Appliance (CORENET-7505, CORENET-7506, CORENET-7511): prove shipped-image behavior and security.**

- Boot every approved on-prem format and raw disks as AMIs; test persistent reboot state, launch access
  and approved payload and egress behavior.
- Scan embedded and runtime-fetched dependencies. Check FIPS builds, runtime and payloads on supported
  architectures, supported BGP authentication, automated SSH rotation, access restrictions for required peers and endpoints and bridge exposure.

**Simulated EVPN (CORENET-7508): separate shipped coverage from unfinished proof.**

- The shipped containerlab topology covers the appliance, relay and workload. Three-AS
  eBGP reaches Established, Type-2 and Type-3 routes exchange and bidirectional L2 passes.
  The collection’s deploy.yml configures it in a test EE; its health check validates it.
- Add explicit pytest and testinfra assertions.
- Deferred work is VNI isolation (unbuilt; planned expected failure (xfail) pending its model),
  internet MTU and MSS (CORENET-7514) and frr_exporter and metrics (CORENET-7504).

**DX and VPN (CORENET-7500, CORENET-7501, CORENET-7514, CORENET-7520): qualify the actual transport path.**

- Check VIFs, gateways, routes, inner MTU, DF and MSS, oversized UDP drops without
  fragmentation, IKE, IPsec, failover, and dynamic BGP and TGW ECMP where claimed. Keep VPN relays outside
  the data path.
- Preflight UDP reachability and workload MTU; establish latency and loss baselines, acknowledge
  internet limits and measure the WireGuard relay bottleneck.

**HA and lifecycle (CORENET-7502, CORENET-7503, CORENET-7510): prove failure recovery and upgrades.**

- Check on-prem LACP and shared Ethernet segments (ES), dual-appliance inventory,
  Type-1 and Type-4 routes, DF and BFD, absence of duplicate broadcast, unknown-unicast
  and multicast (BUM) traffic, and MAC re-advertisement.
- Exercise FRR crash, power and cable recovery, relay ECMP, tunnel survival and returning-relay
  BGP recovery; run pre- and post-upgrade checks, serial upgrades, failed-validation automatic rollback
  and configuration compatibility.

**OCP interoperability (CORENET-7512, CORENET-7513, CORENET-7515): qualify the selected cluster payload.**

- Pin OCP; exercise native APIs for primary CUDNs, VTEPs, FRRConfiguration and
  RouteAdvertisements, their prerequisites, advertisements, multiple VNIs and route
  targets (RTs), and day-2 EVPN CUDN addition.
- Test supported policies and services and ARP suppression
  ([handoff](networking-spec.md#required-handoff-to-ciqe)), updates with connected fabric,
  and removal of production standalone VTEPs.

**End-to-end (CORENET-7516–CORENET-7519): prove traffic, isolation and recovery at scale.**

- Test ARP, BUM, TCP, UDP, isolation, and forward and reverse propagation across every
  ASN and a second OCP cluster with another ASN. Exercise flaps and reconvergence at
  every hop, MAC mobility, gratuitous ARP (GARP), withdrawal, rapid moves, duplicate
  detection, cutover and rollback under traffic.
- Test appliance, relay, node, DX and VPN failures, storm containment, convergence at
  100, 500 and 1000 MACs, and latency and throughput during recovery.

**AAP and publication (CORENET-7504, CORENET-7509, CORENET-7521–CORENET-7524, OSDOCS-20531): prove operations and support.**

- Apply deployment, add-stretch, health-check and upgrade templates as code to disposable AAP; validate
  surveys, webhook GitOps, RBAC and production approval.
- Version dashboards, alerts and docs. Test native rule syntax and units and live series,
  labels and query states, including VNI and MAC from the [agreed source](#metrics-corenet-74997504).
- Name supported OCP, AWS-region, FRR, transport and on-prem combinations and transport
  bandwidth limits. Supply release notes, support boundaries, and security and performance sign-off.

### OCP qualification lanes

#### Cases and evidence

Coordinate with CORENET-7075 and CORENET-7564’s BGP and EVPN OTE lane. It silently omits EVPN unless
the EVPN feature gate, FRR provider, local gateway and external FRR are present.
Currently, only bare-metal local-gateway BGP lanes qualify. Require nonzero EVPN counts
([evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs)).
On 5.1 and 5.2 the serial lane lacks EVPN; add OTE serial coverage (CORENET-7467).
Required BGP and OTE jobs are manually triggered: always_run false, no run_if_changed, and
require_manually_triggered_jobs unset. Tide blocks only after execution. Invoke selected
payload qualification explicitly; these jobs gate OVN-K changes, not EGA candidates
([#85832](https://github.com/openshift/release/pull/85832),
[CNO 83e107c9](https://github.com/openshift/release/blob/83e107c90ccaf987752096257c7489e4bc022a22/ci-operator/config/openshift/cluster-network-operator/openshift-cluster-network-operator-main.yaml),
[chronology](source-evidence.md#ocp-evpn-suite-and-job-history)).
Merged configuration doesn’t prove candidate execution. Run new minor-release (y-stream) nightly and engineering-candidate (EC) payloads
before expanding support; periodic lp-interop jobs can host this.
After preparation, record operand digests and CNO management state; reject undeclared image
overrides or disabled reconciliation ([example](prior-art.md#preserving-the-test-subject)).

#### Clusters and accounts

Select an owned external-router topology; stock cloud or HyperShift is insufficient.
HPSTRAT-714 targets ROSA; OCPSTRAT-3413 leaves management mode open.
For supported ROSA HCP, use actual ROSA through rosa-aws-sts-hcp, like BGP CC, or Konflux
rosa-hcp-provision. CORENET-7546 adds bare-metal HyperShift BGP and EVPN CI.
Extend BGP CC’s ipi-aws and ROSA setup for the FRR provider and advertisements with local gateway, VTEP and
external relay ([adapters](prior-art.md#openshift-ci-adapters)).
Its profiles are `openshift-org-aws` and `rosa-e2e-01`; PerfScale uses aws-perfscale-qe.
TGW, VPN and relay lanes need owned profiles, Boskos leases and credentials, and an
`openshift/release` cluster-profiles-config.yaml entry, optionally restricted to a repository or tenant
([how-to](https://docs.ci.openshift.org/how-tos/adding-a-cluster-profile/)).
Default quotas are [five TGWs/account](https://docs.aws.amazon.com/vpc/latest/tgw/transit-gateway-quotas.html)
and [five private gateways/Region](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html),
both adjustable. Boskos can select any shared-profile member; Test Platform must
approve IAM permissions and quota headroom on every member before reuse.

#### Transports and labs

Exercise VPN wholly in AWS using a simulated public-address on-prem gateway such as Libreswan.
DX needs a hosted partner connection with a [transit VIF](https://docs.aws.amazon.com/directconnect/latest/UserGuide/direct-connect-transit-gateways.html);
the lab’s planned private VIF cannot attach to TGW. Hosted connections support transit at
any speed, but require a jumbo-capable parent to enable jumbo and qualify the 1550-byte path.
Keep DX in release qualification; agree frequency and evidence reuse with QE, retaining candidate
binding and coverage.

Reuse utilities from CORENET-6549 and CORENET-6838. Closed CORENET-6566 and CORENET-6567 describe manual NSX work and
excluded CI, not automation. Ask CNV’s VCF9 and NSX lab for FRR bridging and MTV to host vSphere and cutover
qualification (CNV-94591, CNV-96841, CNV-96863 and CNV-97081). Its internal network is unreachable from public
Konflux ([cluster](kickoff-decisions.md)). Share useful MCN infrastructure
(CORENET-7006, CORENET-7015, CORENET-7017, CORENET-7083 and CORENET-7084), without depending on that separate operator.

### OCP update paths

Test supported OCP updates with fabric connected and traffic running: record payloads,
node and FRR rollout, route recovery, isolation, continuity and supported retained migration state.
OCPSTRAT-3413 requires cluster lifecycle interoperability; PERFSCALE-5814 expects 5.1 with
4.22 backports. Use approved paths; include 4.22 → 5.x only if offered.
CORENET-6989 passed BGP but deferred EVPN-to-EVPN; QE must obtain EVPN results, and releng
must bind them to the candidate and matrix ([evidence](prior-art.md#ocp-upgrade-qualification)).

### Support scope and scale

Correct CORENET-7501’s wording about private VIFs and TGW as directed on 2026-10-01 for transit VIFs; Jira remains
uncorrected. Resolve inner MTU with Architecture before implementing checks: 1500-byte workloads
need jumbo DX; AWS VPN permits at most 1396 bytes
([handoff](networking-spec.md#required-handoff-to-ciqe)).

Obtain AWS and OCP support authorization. CORENET-7094 is on-prem; published OCP 4.22 EVPN and BGP
support is bare-metal only. OCPSTRAT-2448’s AWS BGP was closed as Obsolete; OCPSTRAT-3267 provides
AWS and ROSA routing through Route Server and BGP CC. Qualify OCPSTRAT-3413’s 5.1 matrix payloads,
beyond 4.22; successful AWS testing doesn’t establish support
([limitations](https://docs.redhat.com/en/documentation/openshift_container_platform/4.22/html/advanced_networking/bgp-evpn-for-user-defined-networks)).

Begin with an IPv4 underlay, advertisements, routingViaHost:true and ipForwarding:Global;
qualify expansions. The API permits 4094 combined MAC and IP VRFs per VTEP; that doesn’t establish tested scale. CORENET-7537’s 1000 CUDNs and CORENET-7519’s 1000 MACs measure different things.
Agree dimensions and budgets for CUDNs, external routers, pod density, and on-prem and
cloud traffic with
[PERFSCALE-5814](https://redhat.atlassian.net/browse/PERFSCALE-5814).
[PRFRSR-345](https://redhat.atlassian.net/browse/PRFRSR-345) leaves targets open and expects
backport QE. [OCPSTRAT-3769](https://redhat.atlassian.net/browse/OCPSTRAT-3769) owns 5.1 OCP
scale, CPU and latency characterization; use its cluster limits and measure candidate
appliances and transports here. The merged AWS workload remains unqualified.
Use CORENET-6581, OCPSTRAT-3054 and OCPSTRAT-3770 telemetry contracts and selected-version dashboard tests.

## 4. Promotion and operation

### Release entry gates

Set production `release.appstudio.openshift.io/auto-release: "false"`; choose
stage automation deliberately. Before creating Releases, verify the exact candidate’s
tests and approvals; record candidate, channels and approver. Control Release creation and
gate and publisher changes: disabled auto-release and author labels don’t enforce approval.
Manual release doesn’t prove gate success; keep one-shot Releases outside reconciled GitOps.

Check applicable shipping freezes and approved exceptions at entry and delayed retries. Conforma’s configured
calendar isn’t a live check; agree release-owner enforcement until platform support exists
([evidence](source-evidence.md#5-release-configuration-and-publication-need-their-own-gates)).
Validate resolved RP → RPA → ECP and destination against the approved application and line.
Trial the policy on complete and channel-mapped Snapshots; mapping can remove base matches
([policy](bib-configuration-spec.md#enterprise-contract-and-package-access)).
Label-based RPA lookup checks origin, not application allowlists (RELEASE-2372).

Recheck named suites and approved test revisions at release entry, including collection
publishing. Reject missing, skipped or failed evidence and infrastructure failures despite green aggregate statuses.
A tenant pre-release pipeline may precede managed release. Manual validation and Conforma do
not enforce arbitrary EVPN tests; tenant-only publishers also need artifact policy because
omitting managed targets omits managed verification.
Preflight, publisher and finalPipeline must fail the Tekton run on failure or missing evidence.
The controller checks Succeeded, not TEST_OUTPUT; successful exits with failure reports
don’t block release. Test both reported failure and missing required evidence.

### Source and vulnerability assessment

Verify every attested repository and commit, including nudges, against approved source and line.
Snapshot fields and push labels alone are insufficient; branch-tip equality would reject valid
old candidates.

Reassess exact-candidate vulnerabilities within Security’s freshness window, including
embedded, runtime and non-RPM payloads. Retain scan time, scanner, database, policy and exceptions. Read complete reports for expected components and platforms: Clair SCAN_OUTPUT
can omit fixable findings without RHSA links
([reporting](prior-art.md#security-inventory-handoff)).
KRD roots exclude cve.cve_blockers (KONFLUX-7113); verify EVPN’s deployed policy.
KONFLUX-15693 (approved September 28, estimated October 30) would block missing Critical
errata after 30 days and Important errata after 90 days, warning on younger gaps. Its September 7 thread
proposed warnings first; verify blocking activation. Merge pinned-base and lockfile updates
within those windows; [scheduled same-commit rebuilds](https://konflux-ci.dev/docs/building/scheduled-builds/)
cannot refresh hermetic inputs. Keep Security preflight until deployed coverage is equivalent.

Confirm embargo clearance per public channel; map fixed CVEs to all affected delivered components. Managed checks inspect listed release-note CVEs without discovering omissions.
Disk CDN lacks that check; retain preflight clearance until equivalently enforced
([delivery](bib-configuration-spec.md#customer-delivery-channels)).

### Publication

Publish approved artifacts via authenticated registry.redhat.io for bootc updates, disk CDN,
approved AMI channel and Hub or Galaxy. Put dashboards and alerts in the collection, such as
monitoring-role files; CORENET-7522 needs no extra channel.

Use retained Release status, managed and internal results and published identities as the
completion and retry ledger. Add missing readback without a new database or service. Before replacing
Releases, reconcile side effects and unfinished work with the owner. Marketplace needs vetting
evidence, version and artifact reconciliation and approved retirement and rollback settings
([channels](bib-configuration-spec.md#customer-delivery-channels)).
Assert exact mapped names, digests and bill-of-materials coverage: unmatched names disappear;
singleComponentMode can reject manual Snapshots. Check disk files, unique destinations
and per-component checksums.

Define partial-publication recovery and customer-tag advancement. rh-advisories can skip
historically released Snapshots; retry success doesn’t prove tag restoration. Stage-test approved
skipFilter:true republication or tag restoration and verify live digests. Separately test
correct-digest retries with missing SBOM or attestation attachments: push-snapshot skips matching
digests without checking metadata; skipFilter doesn’t override that. Prove owner repair
and reject incomplete readback ([implementation](source-evidence.md#5-release-configuration-and-publication-need-their-own-gates)).
Serialize mutable channels and recheck current versions before retry. Old candidates need
rollback authorization; auto-release supersession doesn’t order manual promotions.
Test two approved candidates completing out of order, then retrying the older.

Registry releases have no self-service rollback. The cached releng draft
[SOP f4f0e13](https://gitlab.cee.redhat.com/konflux/docs/sop/-/blob/f4f0e13/releng/container-release-rollback.md)
covers bootc. It uses Pub to remove or repoint tags, edits Pyxis and retracts advisories.
Repointing requires an existing tag on the correct digest; give releases immutable tags.
Cached BGP CC adds `{{ git_sha }}` and `{{ labels.version }}-{{ timestamp }}` beside moving
`{{ labels.version }}`. Agree releng recovery before appliances follow update tags; bad tags
reach every appliance upgrading before repair.

### Customer readback

Use RP finalPipeline or equivalent publisher readback with representative customer permissions,
subscriptions and launch access. Verify downloads and checksums; registry pulls and required
signatures, SBOMs, attestations and source; collection install; and published AMI launch.
Match the launched ID and booted identity to the ledger. Adapt RHEL AI’s latest-in-version-stream
Marketplace smoke for exact release identity ([example](prior-art.md#runnable-test-patterns)).
Private AMIs and Pulp uploads don’t suffice (RHELDST-25997).
Failed readback must fail publication and Konflux Release while retaining the partial ledger.
This detects failures without undoing publication: Pub tag removal leaves cosign and post-quantum (PQC) signatures
with no removal path (SOP). Follow [phase handling/AAP precedent](bib-configuration-spec.md#customer-delivery-channels).

### Security inventory and maintenance

Before production, agree and trial ProdSec’s contract for product, update stream,
SBOM location, and disk and collection inventory. Verify post-publication ingestion; carriers, CI-only SBOMs and
CPEs don’t prove ongoing CVE monitoring. Internal ImageRepository templates register build-push
SBOM webhooks to Bombino, including Portal disks; ask ProdSec whether that or release-time
ingestion applies. Reuse approved inventories and services
([examples](prior-art.md#security-inventory-handoff)).
Apply the same gates to vulnerability and maintenance releases. Record release, Networking, QE,
AWS-cleanup, Security, AAP and support owners, rollback authority, evidence retention and
incident routing.

## Completion

Use the [delivery plan](delivery-plan.md#next-mergeable-work) for next work.
Completion requires traceable artifacts from the tested compatible set, all applicable gates,
customer publication and installation, and exercised upgrades, rollback and cleanup. Acceptance
needs real target-cluster builds; this plan audit claims none.
