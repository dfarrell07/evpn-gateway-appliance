# EVPN Gateway Appliance (EGA) — CI/CD implementation and release plan

Deliver a tested, traceable bootc image, on-prem disks, AMI and collection. Source CI
can proceed independently; the emulated EVPN lane is shipped, with explicit assertions
still to add. Next, settle Konflux home/cluster/canary inputs (7–9), approve payloads and
assign standalone/EVPN metrics work (10, 16), and start publication-channel and
product-name/Engineering ID approvals (2, 13–17). Production requires explicit AWS/OCP
support authorization (18; proposed owners: PM / Architecture / QE), exact-candidate
evidence and Security/QE/PM sign-off. Successful AWS testing does not establish support.
Jira criteria remain requirements; decisions need an accountable owner, date and evidence
in [kickoff-decisions.md](kickoff-decisions.md).

Green CI can omit required tests. Qualify the [exact compatible set](#candidate-snapshot)
and verify [customer access](#customer-readback). The credential-free emulated topology
currently runs through a Prow step that receives AWS keys
([execution risk](#test-infrastructure-and-credentials)).

Source-CI boundaries and delivery contracts reviewed 2026-10-15; Jira coverage baseline
2026-10-08. Linked contracts propose implementation and evidence; this document records the proposed
implementation and release design. [Source evidence](source-evidence.md) records
sources, revisions, Jira findings and verification limits.

## Outcome and ownership

Deliver the bootc (bootable container) image as the registry update source, on-prem disks
(qcow2 for 7506/7522; vmdk/ova if vSphere is supported), an Amazon Machine Image (AMI),
and the collection. Jira 7499 names `redhat.evpn_migration`; the 2026-10-02 review directs
`network.evpn_gateway`, with owner/publication approval pending. Include versioned
dashboards, alerts, deployment/lifecycle docs and support boundaries.

7506/7522 require an AMI through an approved AWS workflow, using BIB’s raw disk.
Its customer channel and RHEL entitlement remain open ([decision](kickoff-decisions.md)).
Converting customer RHEL with `bootc install to-existing-root` is test convenience,
not that deliverable unless Jira changes.

The public [repository](https://github.com/openshift/evpn-gateway-appliance) was created
2026-09-28 (DPP-22292), owned by OpenShift Core Networking. It establishes GitHub,
Prow/Tide merges, optional owner-requested Actions and a public Konflux cluster for a team tenant.
Proposed responsibilities: Releng owns 7505/7506/7667/7522 delivery mechanisms;
Networking owns behavior/topology; QE owns qualification. Their evidence gates production,
without blocking unrelated source CI.

The [decision index](kickoff-decisions.md#decisions-at-a-glance) records these open inputs.
All owners below are proposed; review directions still need accountable approval.

| Input and deadline | Proposed owners |
| --- | --- |
| 7–9: product home, cluster and canary setup before Gate B | PM / Engineering / ART (7); Engineering / Konflux platform / releng (8); Engineering / Konflux platform (9) |
| 10: payload/base/package inputs for Gate B; 16: standalone exporter and EVPN-series work before metrics qualification | Networking / PM / Product Security (10); Networking / 7504 owner (16) |
| 2: name/architecture approvals from the start; 17: Engineering ID before stage, remaining product identity before production | PM / Product Security / releng |
| 5: collection-name/publication approval and remaining shape/class/scope/layout | Architecture / AAP content |
| 13: AMI channel/entitlement before stage | PM / cloud publishing / releng |
| 14: stage objects and released-AMI lookup before stage | Releng / channel owners / Architecture |
| 15: collection publisher/destination before stage | PM / AAP content / releng |

[CORENET-7498](https://redhat.atlassian.net/browse/CORENET-7498) requires Direct Connect
(DX) and Site-to-Site VPN; WireGuard is development/test only. Remove legacy
`evpn_cloud_workload` from production; separate emulation/harnesses from collection
content (7515). Terraform remains lab scaffolding. Confirm shipped AWS provisioning roles;
the source intends Ansible. A shipped execution environment (EE) is optional and cannot
replace the collection. Parent [OCPSTRAT-3413](https://redhat.atlassian.net/browse/OCPSTRAT-3413)
requires L2 and feasible L3: qualify L2 first and explicitly decide whether to include/defer L3.

## Sequence: only block work on inputs it needs

| Gate | Inputs needed | Exit evidence |
| --- | --- | --- |
| A — source CI | Use existing Prow verify/tools and reviewed imports for product checks. | Run planning, public-safety, YAML, Markdown and collection checks. Add helper/Dockerfile lint, then image checks when source lands ([queue](ci-source.md#queue)). |
| B — non-releasing Konflux builds | Obtain source access, tenant/cluster/RBAC, approved images/packages and multi-platform-controller (MPC) capacity for privileged-nested bootc and rootful disks. | Prove bootc/provenance, then disk canaries, digest nudge, boot tests and target policy. |
| C-stage — trial publication | Approve stage destinations, credentials, product metadata/Engineering ID and applicable ECP/RP/RPA objects. | Prove stage container/download/AMI/collection installation and launch. |
| C-prod — supported release | Approve matrix/AWS-OCP support, candidate, production destinations/listings and Security/QE/PM sign-off. | Publish that candidate; verify customer paths, rollback and operational handoff. |

Source CI needs no tenant, cloud credentials or channel. Before image import, remove baked
access, private/generated material and unsafe inputs ([audit](source-audit.md#0-public-import)).
Feature completeness, HA qualification, final Marketplace IDs and parent deployment-matrix
choices gate production, not a build canary. During onboarding choose
[registry visibility](https://konflux-ci.dev/docs/building/imagerepository/), label development
artifacts unsupported and apply Red Hat redistribution rules to entitled RHEL content.

Before stage publication, approve inputs, then create the EnterpriseContractPolicy (ECP),
ReleasePlanAdmission (RPA) and matching ReleasePlan (RP). KRD validates ECP references;
submit related managed objects together and tenant changes separately. Validate stage before
production. KRD derives CPE/product stream from the tenant prodsec template; production RPAs
are checked against ProdSec product-definitions, stage RPAs are not. Even stage rh-advisories
requires release-note fields/Engineering ID. Start official-name approval first
([lead times](productization.md)). Delivery repositories originate in production Pyxis and
sync daily to stage ([identity](source-evidence.md#10-production-identity-precedents)).
Marketplace’s approved cloudMarketplacesPrePush can supply private stage AMIs for production
listing IDs; do not wait for final IDs (RHELOPC-2351/2331/2327; merged xKS RPA).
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

Start one bootc Component; add qcow2, raw/AMI and approved vSphere derivatives after packaging
canaries. Bind the collection by its MANIFEST digest and verified
[content chain](ci-bootstrap-spec.md#collection-content-integrity); it need not be a Component.
Eight Components, overlays, exporter images and EEs are not defaults. FRR/node-exporter/
frr-k8s metrics are payload dependencies, not automatically EVPN builds (7505).
For 7522’s runtime-container publication, record approved customer pullspecs/digests and
distribution/maintenance owners; reuse approved distribution and verify customer readback.

### Runtime payload (CORENET-7505)

7505 requires approved upstream FRR/node-exporter images, the frr-k8s metrics binary,
Ansible health checks without another container, and pinned images. The
[image history](source-evidence.md#payload-image-history) explains the OCP mismatch:
community images lack Red Hat builds/security tracking and need PM/Product Security
exceptions. Every supportable option changes Jira; PM owns that correction.

| Option | Payload and consequences |
| --- | --- |
| A — OCP images | Run digest-pinned openshift4/frr-rhel9, or openshift5 for published 5.x, with its frr-metrics. Only 4.22 currently works standalone. This follows the container design and reuses OCP distribution for 7522; approve support outside clusters. OpenShift’s CPE ties fixes to OCP z-streams. Qualify runtime pulls/logically bound images. |
| B — RHEL package | Install frr10 on RHEL 9.8+ or frr on RHEL 10 under systemd; copy digest-pinned 4.22 metrics or build frr-k8s source with Red Hat Go FIPS settings. RHEL errata/support, hermetic builds and bootc rollback cover FRR without a container/pull. RHEL 9.7 lacks frr10; 9.6 EUS delivery is open. The RHEL 9 frr10 stream retires November 2030. |
| C — community | Use source images and quay.io/metallb/frr-k8s only with an exception. |

The 2026-10-01 Networking review of PR #2 directs A with standalone/EVPN metrics changes;
accountable ownership, PM/Product Security approval and 7505’s wording correction remain
pending ([record](kickoff-decisions.md#already-settled)). The 5.1 target needs
openshift5/frr-rhel9, absent from Pyxis on 2026-10-01; openshift4 was published.
Preserve FIPS compatibility. Node-exporter’s source, RHEL base and package access remain open.

Qualify FIPS against the selected build ([compiler/scanner observations](source-evidence.md#payload-compiler-and-scanner-observations),
[payload evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs)).
Node-exporter has no RHEL package; ose-prometheus-node-exporter-rhel9 is OCP’s Red Hat build.
Pin consuming native inputs, retain resolved evidence and verify binary architecture per platform.

### Metrics (CORENET-7499/7504)

7499 replaces frr_exporter with frr-metrics. Upstream frr-k8s 20c36775 has BGP/BFD collectors:

- **Interfaces/services.** Node-exporter 1.12.1’s default
  [netclass](https://github.com/prometheus/node_exporter/blob/6044da783597cc3b57aef7580ddcdcff58a4ee99/collector/netclass_linux.go)
  reports node_network_up, carrier and carrier changes for all devices, including VLAN/bridge/VXLAN/WireGuard;
  netdev supplies traffic counters. Enable systemd, disabled by default, for service state.
  node_network_up=0 includes “unknown,” which can carry traffic
  ([kernel](https://docs.kernel.org/networking/operstates.html)). Optional xfrm, also disabled by default, reports
  aggregate IPsec errors, not per-tunnel state. Use AWS CloudWatch TunnelState for VPN;
  choose an appliance source such as an ipsec-status textfile.
- **BGP/BFD.** Metrics provide per-peer/per-VRF session state and update/keepalive/notification
  counters. Updates approximate churn, not route additions/withdrawals; qualify dashboard
  meaning. BFD supplies control/echo packets and up/down events.
- **Prefixes.** Sent/accepted counts sum all neighbor address families
  ([parser](https://github.com/metallb/frr-k8s/blob/20c36775/internal/frr/parse.go)).
  OCP 4.22/5.1 behave likewise, labeling peer/VRF only; mixed IPv4/IPv6/EVPN sessions
  cannot yield separate EVPN counts.
- **EVPN.** VNI/MAC learning and VTEP/DF alerts lack sources; the legacy L2VPN collector had them.
- **DX/VPN.** CloudWatch [AWS/DX](https://docs.aws.amazon.com/directconnect/latest/UserGuide/monitoring-cloudwatch.html)
  and [AWS/VPN](https://docs.aws.amazon.com/vpn/latest/s2svpn/monitoring-cloudwatch-vpn.html)
  provide state/traffic/rates, including TunnelState. Choose a latency measurement source.
- **OCP.** ovnkube_clustermanager_cluster_user_defined_networks gains transport; CUDN/
  RouteAdvertisements condition metrics are planned ([CORENET-6581](https://redhat.atlassian.net/browse/CORENET-6581),
  Code Review). Confirm selected-release names and OpenShift/upstream collector parity.

Checked 4.22 works standalone; later checked builds require Kubernetes and cannot serve
the 5.1 appliance unchanged ([startup evidence](source-evidence.md#exporter-standalone-startup-behavior)).
The 2026-10-01 standalone direction lacks an owner/approvals; upstream versus maintained
OCP patch remains open. Interim options are 4.22, optional authentication via upstream/patch,
or node-exporter textfiles. Obtain owner approval, qualify standalone behavior and explicitly
configure bind/TLS/authentication; flags/defaults vary.

Before targeting new EVPN series, confirm source, series and implementation owner (16).
Textfiles can expose vtysh JSON/bridge-fdb counts or ipsec-status tunnel state without a
container; upstream collectors are another option. A producer needs ownership, a metric
contract and maintenance; choose with the 7504 owner. Use FRR/bridge diagnostics during early
role/build work; metrics choices do not block source CI.

When rules exist, pin `promtool check rules --lint-fatal` and
[promtool test rules](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)
for healthy/firing/recovery/missing-series cases. Empty healthy alerts are valid.
On the candidate, verify enabled-feature series/labels and controlled dashboard states.
Static tests prove neither live scraping nor notifications. No custom PromQL parser/framework
is needed; tool/runtime/consumer proof belongs to later rule PRs.

### Disk formats and the collection

7523’s environments determine formats. Design places appliances on VMware/NSX, while
7506/7522 name qcow2/AMI. build-vm-image 0.3 emits vmdk/ova; Portal builds vmdk.
Add approved derivatives; qcow2 is no vSphere deliverable. Keep AWS delivery separable;
Azure/GCP are out of scope (7498) and cannot delay it
([precedents](prior-art.md#cross-cloud-delivery-precedents)).

Each collection release names its qualified appliance release. The AWS role currently
chooses newest CentOS Stream 9 when router_ami is empty
([audit](source-audit.md#2-floating-image-references)). Resolve released per-region IDs or
Marketplace product/version and pin bootc updates. Production IDs exist after publication:
publish the collection last with the map, or resolve at runtime. Stage-test either path.

### Konflux resource model

Use checked Portal/KRD Applications, confirming the deployed model. ComponentGroups/
NudgeConfig migration (STONEINTG-1381/1787) and new-model Snapshot UI/release gates
(STONEINTG-1789/1793) require deployed build → Snapshot → test → release proof; CRDs alone
prove no rollout. Each maintained line needs its own branch-build/nudge/stage qualification
and approved source-to-product-version mapping
([branch checks](ci-bootstrap-spec.md#konflux-implementation-checks)).

### Inputs and updates

Declare inputs natively in Containerfiles, BIB wrappers and release references; retain one
resolved build record, without another inventory/converter. Track versions plus digests;
7505 permits tags/digests, but only digests fix images. Synchronize RPM locks/prefetch with
base updates, including native nudges, and record installed versions; FROM does not freeze
repositories. Prove hermetic PR/push bootc builds. Qualify BIB’s networked pulls/tool
installation, inputs, egress and [policy](bib-configuration-spec.md#enterprise-contract-and-package-access)
separately. Assign base/BIB/task/tool/payload/collection update owners and exercise a
dependency/CVE rebuild across the graph. Prove discovery of custom resolver/script/BIB
references; disabled disk MintMaker must not strand updates.

### Nudging

Successful push builds nudge dependencies; this proves no bootc ITS success. Use nudges
to construct candidates, then require source and derivative evidence.
Start build-service with build-nudges-ref; approved integration-service uses NudgeConfig/
immediate. Qualify controller deployment separately from ComponentGroup migration
([history](source-evidence.md#nudge-controller-migration-history)). Verify ownership before
changes: the API accepts validated edges, but implementation skips them and ignores
gatingGroup ([evidence](source-evidence.md#1-candidate-construction-and-qualification-are-separate)).
Coalesce derivative PRs with the common-branch annotation; build-nudge-files controls
rewrites and PaC CEL controls builds. Prevent disk-only updates rebuilding bootc in a loop,
as [BGP CC](https://github.com/openshift/bgp-cloud-connector/blob/4e507d5d49/.tekton/bgp-cloud-connector-operator-push.yaml)
does by skipping digest-script-only, bundle/ and catalog/ pushes.
Prove both wrapper updates, builds and consumed digests. Detect stranded branches/PRs,
assign recovery owners and test reused-branch repeat updates; GitLab auto-merge left
branches that blocked nudges in KONFLUX-15909.

### Candidate Snapshot

Automatic Snapshots combine the new Component with Global Candidate List entries;
they can pair new bootc with old disks or one derivative
([behavior](https://konflux-ci.dev/docs/testing/integration/snapshots/)).
Assemble verified runs/attestations through run-to-Snapshot associations. Use UID and
pipelinesascode.tekton.dev/sha, never newest timestamps (KONFLUX-16041).
Bound signing/Snapshot waits; quota/admission can leave green builds without Snapshots
(KONFLUX-13079). Recover verified outputs or rebuild, then qualify.

Reject missing/incompatible Components. Construction can omit first/unpromoted,
git-source-less or invalid-digest Components, including racing builds, recording only
test.appstudio.openshift.io/create-snapshot-status. Check the actual expected set.
Bind both disk inputs to the bootc digest, resolving index/platform children
([checks](bib-configuration-spec.md#verified-task-baseline)); stock provenance has no
dedicated bootc-input result. Nudge commits can legitimately differ, so require no identical SHAs.
Test the selected collection with the disks, recording its commit/MANIFEST digest explicitly.
Snapshot source identifies it only in a shared repository; separate repos need that input
or a carrier Component.

Use native [jq](https://jqlang.org/manual/#invoking-jq) and the
[local illustration](source-evidence.md#candidate-component-set-jq-probe), without a new
parser/schema service. Its exact-set/digest-suffix checks do not prove registry-reference
validity, trusted evidence, disk binding or deployed enforcement.

### Evidence and retention

Retain source/nudge commits; bootc/disk index/child and companion source-container digests;
collection version/archive checksum/verified manifest; payload inventory; BIB/config hashes;
task bundles; resolved policy/data; Snapshot namespace/name/UID; test revisions/results;
publication records; and AMI account/region IDs with backing-disk checksum. Preserve them
beyond PR registry expiry and garbage collection.

Protect candidates during qualification/approval with
test.appstudio.openshift.io/keep-snapshot set to true or an approved Go duration
(for example 720h from creation). Assign expiry/removal ownership. GC counts, rather than
ages, roughly 640 push/70 PR Snapshots per tenant (quota 1024), plus five latest unreleased
push Snapshots per Component. Busy nudges can delete unprotected candidates in 1–2 days.
Invalid durations leave them unprotected; protected CRs count against limits and protect
no blobs, signatures or run evidence.

Release protection lasts until KubeArchive removes the Release: default five days,
releaseGracePeriodDays at most 30. Set it deliberately, retrieve older records through
KubeArchive and recreate old candidates from the bill of materials
([retention](https://konflux-ci.dev/docs/releasing/create-release-plan/)).
With execution-site owners, prove independent post-pruning retrieval of build/test/publisher
evidence; reuse records and export only needed qualification/recovery logs.
Define readers/sanitization per destination. Preserve useful public identities/counts/
diagnostics; restrict customer/lab material and prove completeness/safe forge reporting
([CI contract](ci-bootstrap-spec.md#evidence-visibility)).

Releasable images must omit quay.expires-after, including never. Preserve release/upgrade
baselines through Component/tenant retirement: ImageRepository deletion can remove Quay
repositories without expiry labels. Approve durable storage or owned preservation and prove
retrieval/verification after build credentials disappear. Include AMI-recreation raw disks,
released collection tarballs, source containers and signed metadata; customer raw downloads
are optional ([Snapshot GC](https://konflux-ci.dev/docs/testing/integration/snapshots/#quotas-and-garbage-collection),
[deletion](https://konflux-ci.dev/docs/building/deleting/)).

## 1. Source and collection CI

Use the [source queue](ci-source.md#queue) and [bootstrap sequence](ci-bootstrap-spec.md#later-sequence)
for independent Make checks, roles, native builds and updates. Those contracts own tools,
pins and selected-runner proof; preserve coverage until parity. Roles need reviewed inputs/
runners, not destination approval; local builds need no tenant. Konflux still needs Gate B
provenance/SBOM, and publication needs supported Ansible/AAP checks.
Start one Molecule scenario, extend to every shipped role (7667), reuse role validation/
preflight and reject invalid network/transport inputs before mutation.
Keep normal checks unprivileged and dedicate systemd/kernel/VM/cloud/physical capacity.
Fix [audit findings](source-audit.md) at their gates. Verify [source checks](ci-source.md#how-to-add-a-check);
runner/context/trigger/status changes need failing-run Tide proof.

Keep collection CI independent. Choose [publisher/destination 15](kickoff-decisions.md),
with optional owner-enabled SHA-pinned release_ah.yaml (PCO-1330), AAP Zuul or trusted native
publishing ([precedents](prior-art.md#collection-publication-precedents)).
Require tested manifest identity, restricted credentials and approval
([contract](ci-bootstrap-spec.md#collection-and-ee-artifacts)); Actions is optional.
7499’s interim internal Hub (task breakdown §1.5.16) can use disposable 7509 AAP’s private
Hub/trial destination, labeled unsupported. Use a carrier only for Snapshot inclusion; shipped
EE remains optional.
For 7667, agree approved Hub/Galaxy, class/support/namespace/importer/signing/approval with AAP.
Role-only content is directed toward validated content without support requirements;
certified content excludes community dependencies ([guidance](https://access.redhat.com/articles/4916901)).
Prototype community.aws usage and reviewed actual/declared imports determine class.
CDN/RPM needs separate scope; all publishers need trial/approval/signature proof.
Native Konflux publishing remains unfinished (KONFLUX-5470).

## 2. Bootc and disk builds

Follow the [Containerfile contract](containerfile-refactor-spec.md) for approved inputs,
RPM locks/prefetch, hermetic builds, filesystem lint, labels/policy, source publication and
lifecycle. Source archives must cover shipped platforms/payloads/submodules with publishable
inputs. Prove service management, reboot and retained-state upgrades; begin a non-releasing
canary and justify policy exceptions.

Follow [BIB](bib-configuration-spec.md) for wrapper/TOML/tasks, approved bundles,
platform maps, substantive trusted software bills of materials (SBOMs) and source binding. Build disks with customer update
origin; origin/customization rebuilds create new candidates. Qualify persistent registry
auth/signature trust through install/switch/serial HA upgrade/rollback, retaining config/payload.
Keep stage trust/credentials on disposable hosts.

Compare RHEL AI MAPT/cloud-importer and xKS Testing Farm/tmt against actual size, storage,
network and identity needs; helper VMs/multi-region replication are optional.
Extract explicit OCI platform/layer, reuse only ledger-matching imports and launch that AMI ID.
Prove access, booted identity, health, persistence and reboot, including after harness dependency
installation ([backend](bib-configuration-spec.md#disk-validation-and-aws-lifecycle)).
Names/SHAs are insufficient. Frequent relay/interop runs may convert package-mode RHEL 9.6+/10
AWS instances with system-reinstall-bootc, wrapping bootc install to-existing-root
([procedure](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_image_mode_for_rhel_to_build_deploy_and_manage_operating_systems/deploying-the-rhel-bootc-images));
CI may call the wrapped command directly. Release qualification still boots the imported customer AMI.

## 3. Integration gates and test infrastructure

### Required tests and contexts

#### Result integrity

- Required ITSs must match the candidate's context. The Snapshot's
  `AppStudioTestSucceeded` verdict counts only required (non-optional, context-matching)
  scenarios and is `True` when there are none ("no required testing pipelines defined"), so
  an ITS that is deleted, misnamed or filtered out by context passes the Snapshot silently.
  Test Tasks must emit valid `TEST_OUTPUT`; a PipelineRun-only result is insufficient.
- The controller can pass successful pipelines with missing or skipped results, so
  enforce expected task / assertion coverage and reject missing evidence or
  infrastructure failure explicitly. Define permitted warnings; they are passing
  outcomes in Konflux.
- Require every named prerequisite to exist and finish with an accepted verdict; a
  completion waiter is insufficient
  ([checked helper behavior](source-evidence.md#2-green-status-is-not-complete-release-evidence)).

#### Context matching ([semantics](https://konflux-ci.dev/docs/testing/integration/choosing-contexts/))

- `component_<name>` matches that component's PR and push builds; multiple contexts are
  **OR**, not AND. It does not cover arbitrary manually assembled Snapshots.
- Use component tests for PR feedback and a separate non-optional **`push`-context**
  candidate suite. That context also covers ordinary manual Snapshots with no PaC
  event/PR labels. Check the complete set before expensive qualification.
- A strict `application`-context consistency test would also reject a bootc PR paired
  with old disks, preventing the merge that produces the downstream nudge.
- There is no built-in “staging” ITS context.

#### The candidate sequence ([controller order](source-evidence.md#1-candidate-construction-and-qualification-are-separate))

1. A bootc PR's group Snapshot has no derivatives. A nudge PR that rebuilds both disks
   does produce a complete group Snapshot for pre-merge checks.
2. After the nudge merges, each derivative's push build updates the Global Candidate
   List before its Snapshot is created, so the last derivative's push Snapshot normally
   holds the new bootc and both new disks. Qualify that Snapshot as the candidate.
3. The consistency preflight rejects earlier, incomplete push Snapshots. If a failed
   status on every bootc merge would mislead, report them as `SKIPPED` instead, which
   release preflight also rejects.
4. Construct a manual Snapshot only when no push Snapshot is complete, such as after a
   missing Snapshot or racing builds, and run the same required tests on it. Do not use
   an `override` Snapshot merely to select a release: it also changes the Global
   Candidate List.

Prove this PR → push → nudge → complete candidate sequence on the target cluster before
making the checks blocking.

For the Application baseline, put consistency/policy preflight before provisioning
tasks inside each costly candidate pipeline. If ComponentGroups are approved,
`testGraph` can order ITSs: set `failFast: true` on gating dependencies and prove
their contexts match; the controller omits absent/filtered parents. Select the
complete Snapshot without skipping on a different triggering component.
[Ordering contract](https://konflux-ci.dev/docs/testing/integration/order/).

### Test infrastructure and credentials

Prove that changes to test infrastructure execute at the intended revision before
making those tests blocking. Record resolved Pipeline/Task identities; use
approved immutable test revisions for release qualification.
See the [resolver canary](ci-bootstrap-spec.md#konflux-implementation-checks).

Tests consuming AWS/lab credentials run with approved source/pipeline revisions
and bounded permissions; prefer the documented Konflux OIDC → AWS STS federation
over static keys ([federation contract](bib-configuration-spec.md#disk-validation-and-aws-lifecycle)).
Enforce the [execution boundary](ci-bootstrap-spec.md#konflux-implementation-checks)
outside contributor-controlled code; publication credentials stay in release
workflows. Preserve diagnostic evidence before teardown. Key resources, evidence
and leases by PipelineRun UID; retries
must be idempotent and concurrent attempts isolated. Exclusively lease shared labs.
Reconcile the accepted attempt with the Snapshot's scenario reference. Canary
duplicates, cancellation and deterministic subnet allocation (CORENET-7120).
Reuse the selected backend's durable resource records and cleanup, plus an owned
scheduled reaper that protects active runs and retained releases. A retained run artifact
can be the ledger; this does not require a new database, service or account-wide cleanup
tool. The [AWS lifecycle contract](bib-configuration-spec.md#disk-validation-and-aws-lifecycle)
defines retention, inventory, expiry and deletion proof; monitor remaining owned resources.

The emulated EVPN lane (CORENET-7508) itself needs no AWS/lab credentials, but its Prow
test sets the `openshift-org-aws` cluster profile to provision the VM, and ci-operator mounts
that profile, including its AWS keys, into every step, including the step running the
PR-built CI image. The [runner procedures](source-evidence.md#emulated-evpn-runner-procedures) retain the
inner/remote entry points and image/EE preparation. The lane remains portable across Prow
and hosted VMs.

openshift/release [#87688](https://github.com/openshift/release/pull/87688)
(merged 2026-10-29) wires `ci/prow/e2e` to `run_remote.sh` on an EC2 VM from the
`openshift-image-based-infra-aws-ec2` chain.

### Required gates

| Required gate before supported production | Acceptance coverage / owner handoff |
| --- | --- |
| Source/API | 7499, 7501, 7667: packaging, idempotent deploy/teardown, every shipped role, validation before mutation; real trunk/VMware qualification where supported |
| Appliance | 7505, 7506, 7511: boot of each approved on-prem format and raw/AMI, reboot persistence, approved payload/egress behavior, security scanning of embedded and runtime-fetched dependencies, launch access, FIPS build/runtime and payload checks on supported architectures, supported BGP authentication, automated SSH key rotation, access restricted to required peers and endpoints, and a bridge exposure review |
| Simulated EVPN | 7508: appliance + relay + emulated workload on a containerlab fabric, three-AS eBGP Established, Type-2/3 routes, bidirectional L2 (shipped — configured by the collection's `deploy.yml` in a test EE, validated by its health check). Deferred: VNI isolation (not yet built; planned as xfail pending an isolation-model decision), internet-mode MTU/MSS to 7514, frr_exporter/metrics to 7504. Still to add: explicit pytest/testinfra assertions |
| DX and VPN | 7500, 7501, 7514, 7520: actual VIF/gateway/route path, inner MTU/DF/MSS, oversized UDP drop without fragmentation, IKE/IPsec, failover and dynamic-BGP/TGW ECMP when claimed; VPN relay outside data path; preflight for UDP reachability, workload MTU, latency/loss baselines and acknowledged internet-mode limits; the WireGuard relay bottleneck measured |
| HA and lifecycle | 7502, 7503, 7510: on-prem LACP/shared ES, dual-appliance inventory, Type-1/4 and DF/BFD behavior, no duplicate BUM, MAC re-advertisement, FRR-crash, power-loss and cable-pull recovery, relay ECMP, tunnel survival and BGP recovery when a relay returns; pre/post checks, serial peer upgrades, automatic rollback on failed validation, configuration compatibility |
| OCP interoperability | 7512, 7513, 7515: pinned OCP release, native primary-CUDN/VTEP/FRRConfiguration/RouteAdvertisements APIs, correct prerequisites and peer advertisements, multiple VNIs/RTs and day-2 addition of a new EVPN CUDN; supported policies/services and ARP suppression per the [networking handoff](networking-spec.md#required-handoff-to-ciqe); OCP updates with the fabric connected; no production standalone VTEP |
| End-to-end qualification | 7516–7519: ARP/BUM/TCP/UDP, isolation, forward and reverse propagation across every ASN, second OCP cluster/distinct ASN, BGP flap and reconvergence on every hop, MAC mobility/GARP/withdrawal, rapid moves and duplicate detection, cutover/rollback under traffic, appliance/relay/node/DX/VPN failures, storm containment, convergence at 100/500/1000 MACs and latency/throughput during reconvergence |
| AAP and publication | 7504, 7509, 7521–7524, OSDOCS-20531: deploy/add-stretch/health/upgrade templates, validated surveys, webhook GitOps, RBAC and production approval, applied as code to a disposable AAP; versioned dashboards/alerts/docs with native rule syntax/unit tests and expected series/labels/query states on a running candidate, including 7504's VNI/MAC views from the [agreed metric source](#metrics-corenet-74997504), a support matrix that names OCP, AWS region, FRR, transport, on-prem environment and per-transport bandwidth limits, release notes with support boundaries, and security/performance sign-off |

### OCP qualification lanes

#### Cases and evidence

- Coordinate with CORENET-7075/7564's BGP/EVPN OTE lane, and verify the expected EVPN
  cases actually execute. The OTE suite silently drops its EVPN specs unless the cluster
  has the `EVPN` feature gate, the FRR routing provider, local gateway mode and an
  external FRR container, which only the bare-metal local-gateway BGP lanes provide.
  Require a nonzero EVPN case count; suite success alone is insufficient
  ([lane-by-lane evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs)).
- On 5.1/5.2, the serial lane misses EVPN cases; add OTE serial coverage (CORENET-7467).
  Required BGP/OTE jobs run manually: always_run is false, no run_if_changed is set, and
  require_manually_triggered_jobs is unset. Tide blocks them only once run. They gate
  OVN-K changes, not EVPN candidates; explicitly invoke a lane against the selected
  payload and retain results. [#85832](https://github.com/openshift/release/pull/85832) and
  [CNO 83e107c9](https://github.com/openshift/release/blob/83e107c90ccaf987752096257c7489e4bc022a22/ci-operator/config/openshift/cluster-network-operator/openshift-cluster-network-operator-main.yaml)
  are merged configuration, not candidate/case proof
  ([paths and chronology](source-evidence.md#ocp-evpn-suite-and-job-history)).

- Run the interoperability suite against each new y-stream's nightly/EC payloads before
  extending the support matrix; OpenShift CI's periodic layered-product `lp-interop`
  jobs are an existing mechanism.
- Record actual operand digests and CNO management state after job preparation;
  qualification of the supported payload must reject undeclared image overrides or
  disabled reconciliation ([conditional FRR override example](prior-art.md#preserving-the-test-subject)).

#### Clusters and accounts

- Choose a provisioner/profile or owned lab with the required external-router topology;
  a stock cloud/HyperShift cluster does not establish that capability.
- HPSTRAT-714 names ROSA as a target, while OCPSTRAT-3413 leaves managed versus
  self-managed unstated. If the 7523 matrix includes ROSA HCP, qualify it on ROSA
  clusters: OpenShift CI's `rosa-aws-sts-hcp` cluster profile, as BGP Cloud Connector
  uses, or the integration catalog's `rosa-hcp-provision` task in Konflux. CORENET-7546
  is adding BGP/EVPN e2e CI on bare-metal HyperShift.
- BGP Cloud Connector's OpenShift CI jobs already enable the FRR provider and route
  advertisements on `ipi-aws` and ROSA HCP clusters; extend that setup with local
  gateway mode, the VTEP and an external relay for an AWS EVPN lane
  ([example](prior-art.md#openshift-ci-adapters)).
- Those jobs use shared cluster-profile accounts (`openshift-org-aws`, `rosa-e2e-01`),
  while PerfScale's AWS EVPN job has its own `aws-perfscale-qe`. Lanes that create TGWs,
  VPN connections and relays need an owned profile: Boskos leases, credentials and a
  `cluster-profiles-config.yaml` entry added through `openshift/release`, optionally
  restricted to the repository or a Konflux tenant
  ([how-to](https://docs.ci.openshift.org/how-tos/adding-a-cluster-profile/)). See the
  [OpenShift CI adapter contracts](prior-art.md#openshift-ci-adapters). AWS defaults to
  [five transit gateways per account](https://docs.aws.amazon.com/vpc/latest/tgw/transit-gateway-quotas.html)
  and [five virtual private gateways per Region](https://docs.aws.amazon.com/vpn/latest/s2svpn/vpn-limits.html)
  (both adjustable), and Boskos can assign any member of a shared profile. Reusing
  `openshift-org-aws` instead needs Test Platform approval of IAM and quota headroom on
  every member.

#### Transports and labs

- Site-to-Site VPN can be exercised wholly in AWS with a simulated on-prem gateway (for
  example, Libreswan on an instance with a public address).
- DX needs a partner hosted connection. The lab Terraform plans a hosted *private* VIF,
  which cannot attach to a transit gateway; a TGW profile needs a
  [transit VIF](https://docs.aws.amazon.com/directconnect/latest/UserGuide/direct-connect-transit-gateways.html),
  which AWS supports on hosted connections of any speed. Order one whose parent connection is jumbo-capable, since AWS can enable jumbo frames
  on a hosted connection only then, and the 1550-byte path cannot be qualified without
  them. Run DX qualification in the release lane; agree its frequency and any
  evidence reuse with QE, preserving candidate binding and required coverage.
- CORENET-6549/6838 supply real reusable test utilities. CORENET-6566/6567 explicitly
  describe manual NSX qualification and excluded CI work: Closed is not evidence of
  automated coverage.
- CNV is building a VCF9/NSX lab in which an FRR bridge VM plays the on-prem appliance's
  role toward OCP EVPN, then validating MTV migration over it
  (CNV-94591/96841/96863/97081). Ask CNV to host the vSphere disk and cutover
  qualification there rather than building a separate NSX lab. That lab is on Red Hat's
  internal network, which public Konflux clusters cannot reach
  ([cluster decision](kickoff-decisions.md)).
- The MCN operator workstream (7006/7015/7017/7083/7084) is separate; share
  infrastructure where useful without making the appliance depend on that operator.

### OCP update paths

Qualify the supported **OCP update paths**, as well as appliance updates, with the
external fabric connected and traffic running. Record before/after OCP payloads,
node/FRR rollout, route recovery, isolation and workload continuity; include retained
post-migration state where supported. OCPSTRAT-3413 explicitly requires cluster
lifecycle interoperability. PERFSCALE-5814 expects a 5.1 release with backports
to 4.22. Select tested versions and update paths from the approved support matrix;
include 4.22 → 5.x only if that path is offered.
CORENET-6989 records passing BGP upgrade tests and deferred EVPN-to-EVPN coverage;
it is not that proof. QE owns these results and
releng binds them to the candidate/support matrix. See the [upgrade
evidence](prior-art.md#ocp-upgrade-qualification).

### Support scope and scale

A TGW-associated Direct Connect gateway requires a transit VIF. The 2026-10-01 review
interprets 7501's "private VIF and TGW associations" that way; Jira correction remains pending. Resolve the other source-contract mismatch, the per-transport inner
MTU (1500-byte workload IP packets need jumbo DX; AWS VPN leaves at most 1396 bytes), with Architecture
before implementing its check, as the
[networking handoff](networking-spec.md#required-handoff-to-ciqe) details.

Obtain explicit AWS/OCP support authorization: CORENET-7094 is on-prem scope, and
published OCP 4.22 EVPN documentation limits support to bare-metal clusters. The
4.22 BGP routing documentation is also bare-metal only; the BGP-on-AWS feature
OCPSTRAT-2448 closed as Obsolete, and OCPSTRAT-3267 now delivers AWS/ROSA routing
through Route Server as the BGP Cloud Connector operator. OCPSTRAT-3413 targets
OpenShift 5.1, so qualify on the 5.x payloads the support matrix names, not only
4.22. A successful AWS test does not establish support.
[OCP EVPN
limitations](https://docs.redhat.com/en/documentation/openshift_container_platform/4.22/html/advanced_networking/bgp-evpn-for-user-defined-networks).

Keep IPv4 underlay, enabled route advertisements, `routingViaHost: true` and
`ipForwarding: Global` as the documented initial baseline;
qualify any expansion explicitly. The 4094 combined MAC-/IP-VRF-per-VTEP API
limit is not a tested scale commitment. CORENET-7537's 1000-CUDN target is distinct
from 7519's 1000-MAC gate. Agree workload dimensions and pass/fail budgets with
[PERFSCALE-5814](https://redhat.atlassian.net/browse/PERFSCALE-5814):
CUDNs, external routers, pod density and on-prem/cloud traffic. Its intake
[PRFRSR-345](https://redhat.atlassian.net/browse/PRFRSR-345) leaves scale targets
open and expects QE coverage of backports. OCP-side EVPN scale characterization
belongs to [OCPSTRAT-3769](https://redhat.atlassian.net/browse/OCPSTRAT-3769)
(5.1), whose linked bugs already record EVPN CPU and latency costs; take cluster
limits from it and measure the appliance/transport path here. Bind measurements
to the candidate; the merged AWS workload still needs product qualification. Use
CORENET-6581/OCPSTRAT-3054/3770 for OCP telemetry contracts and test dashboards
against the selected OCP version.

## 4. Promotion and operation

### Release entry gates

- **Approval and control.** Set production ReleasePlans to
  `release.appstudio.openshift.io/auto-release: "false"`; choose stage automation
  deliberately. Release automation verifies the exact candidate's required tests and
  approvals before creating Release CRs. Record the approval's candidate, channels and
  responsible approver; control who can create Releases and change the gate/publisher
  configuration. Disabling auto-release and setting an author label do not enforce that
  approval. Manual release capability is not proof that product gates passed, and
  one-shot Release CRs do not belong in a continuously reconciled GitOps directory.
- **Freezes.** Check the channel's applicable shipping freezes and approved exceptions
  at release entry and before delayed retries. Conforma's configured calendar is not a
  live freeze check; agree the release owner's enforcement path until the platform
  provides one ([freeze
  evidence](source-evidence.md#5-release-configuration-and-publication-need-their-own-gates)).
- **Resolved configuration.** For managed channels, validate the resolved RP → RPA → ECP
  and destination against the approved application/release line. Canary policy on each
  channel's mapped Snapshot as well as the complete candidate; mapping can remove an
  in-Snapshot base-image match ([policy
  contract](bib-configuration-spec.md#enterprise-contract-and-package-access)).
  Label-based RPA selection currently checks the origin namespace without enforcing its
  application allowlist (RELEASE-2372).
- **Test evidence.** Require the named suites and approved test revisions, not just an
  aggregate green status: contexts or deleted ITSs can leave a suite unexecuted. Reject
  missing, skipped, failed and infrastructure-error evidence. Recheck this in the
  release entry point (a tenant pre-release pipeline can precede managed release),
  including the collection publisher. Manual Release validation and image Conforma
  checks do not themselves enforce arbitrary EVPN integration-test requirements.
  Tenant-only publishers must enforce applicable artifact policy too; omitting a managed
  target also omits its managed verification pipeline.
- **Failing closed.** Tenant preflight, publisher and `finalPipeline` gates must make a
  failed check fail the Tekton PipelineRun. The release controller checks `Succeeded`,
  not ITS `TEST_OUTPUT`; writing a failure report while exiting successfully does not
  block release. Canary both reported failure and missing required evidence.

### Source and vulnerability assessment

- **Source.** For each component, verify attested repository/commit against approved
  source from the intended release line, including reviewed nudge commits. Snapshot
  source fields and a push label alone are not that approval; current branch-tip
  equality would also reject valid older candidates.
- **Vulnerabilities.** Reassess the exact candidate's vulnerabilities within Security's
  approved freshness window, including embedded/runtime payloads; retain scan time,
  scanner/database/policy identities and approved exceptions. Assess full vulnerability
  reports for the expected components/platforms, including non-RPM payloads: Clair's
  `SCAN_OUTPUT` summary can omit findings with an available fix but no RHSA link. Use
  the effective release policy and Security's criteria, with the
  [reporting example](prior-art.md#security-inventory-handoff) adapted to verified evidence.
- **What the release policy blocks.** Reviewed KRD roots exclude `cve.cve_blockers`
  (KONFLUX-7113); verify the effective EVPN policy and deployed enforcement before relying
  on CVE blocking. KONFLUX-15693,
  approved on September 28 (target end date estimate October 30), is meant to block
  releases missing Critical errata older than 30 days or Important errata older than
  90 days; younger gaps only warn. Its September 7 refinement thread floated starting
  release-time checks as warnings before making them mandatory, so confirm when
  blocking is enabled. With digest-pinned, hermetic inputs, errata arrive only through
  merged base-digest and lockfile update PRs; a
  [scheduled rebuild](https://konflux-ci.dev/docs/building/scheduled-builds/) of the same
  commit does not introduce newer pinned base/package inputs. Merge those PRs inside the
  windows, and keep the release preflight for Security's own criteria until the deployed
  gate proves equivalent coverage.
- **Embargo and disclosure.** Verify clearance for every public channel and map the
  release's fixed-CVE list to all affected delivered components. The managed embargo
  check examines the populated release-note CVEs; it does not discover omitted CVEs or
  replace vulnerability assessment. The checked disk-CDN pipeline lacks this task, so
  cover clearance in the existing preflight until the deployed channel proves
  equivalent enforcement. See the
  [disk delivery contract](bib-configuration-spec.md#customer-delivery-channels).

### Publication

Publish the same approved artifacts through channel-specific workflows: bootc registry
(`registry.redhat.io`, authenticated; customers' appliances update from it); disk CDN;
the approved AMI channel; Hub / Galaxy collection. Ship dashboards and alert rules
inside the collection, for example as monitoring-role files, so CORENET-7522's dashboard
publication needs no separate channel.

- **Ledger.** Reuse retained Release status, managed/internal run results and published
  identities for channel completion and retries; add only missing readback evidence to the
  selected evidence store, not another publication service/database. Reconcile
  unfinished work and completed side effects with the release owner before creating a
  replacement Release. For Marketplace, require AMI vetting evidence and reconcile
  existing versions by artifact identity; approve publisher retirement settings against
  the rollback policy ([channel contract](bib-configuration-spec.md#customer-delivery-channels)).
- **Assert before publishing.** Check each channel's exact expected component names and
  digests: mapping silently omits unmatched names, and `singleComponentMode` can reject
  a manual Snapshot. For disk downloads, also check mapped files, unique destinations and
  per-component checksums ([channel contract](bib-configuration-spec.md#customer-delivery-channels)).
  Check channel coverage against the release bill of materials.
- **Partial publication.** Define recovery for a partially published set and when
  customer update tags advance. `rh-advisories` can skip an already released Snapshot
  based on historical advisory data; retry success does not prove a mutable tag was
  restored. Stage-test release-owner-approved `skipFilter: true` re-publication or an
  explicit tag-restoration procedure, then verify live digests. Separately rehearse a
  registry retry with the correct image digest but missing required SBOM/attestation
  metadata: `push-snapshot` skips matching digests without checking attachments, and
  `skipFilter` does not disable this check. Prove a channel-owner repair procedure and
  reject incomplete customer readback
  ([pinned implementation](source-evidence.md#5-release-configuration-and-publication-need-their-own-gates)).
- **Serialization.** Serialize publication per mutable customer channel and recheck its
  current version before a retry; an older candidate needs explicit rollback
  authorization. Konflux's auto-release supersession check does not order these manual
  promotions. Rehearse two approved candidates completing out of order and retrying the
  older one.
- **Rollback.** Released registry content has no self-service rollback. Konflux releng's
  draft [rollback
  SOP](https://gitlab.cee.redhat.com/konflux/docs/sop/-/blob/f4f0e13/releng/container-release-rollback.md)
  (cached; it covers bootc) removes or re-points tags with Pub, edits Pyxis and retracts
  advisories. Re-pointing needs an existing tag on the correct digest, so give every
  release an immutable version tag (the networking org's cached BGP Cloud Connector RPA
  adds `{{ git_sha }}` and `{{ labels.version }}-{{ timestamp }}` beside the moving
  `{{ labels.version }}`), and agree this path with releng before appliances follow a
  customer update tag. A bad image on that tag reaches every appliance that upgrades
  before the fix.

### Customer readback

For Konflux releases, use each ReleasePlan's `finalPipeline`; other selected publishers
must provide equivalent customer readback for their channels:
download/checksum visibility, registry pull and required signatures, SBOMs,
attestations and source content; collection install and published AMI launch.
Use representative consumer permissions and the channel's subscription/launch access.
For AMIs, match the actual launched ID and booted identity to the publication ledger;
RHEL AI's Marketplace smoke example selects the latest match within a version stream
and needs adaptation for an exact EVPN release ([example](prior-art.md#runnable-test-patterns)).
A private test AMI or successful Pulp upload alone is insufficient (RHELDST-25997).
Make failed readback fail the publication workflow and, for Konflux, the Release;
retain the partial-publication ledger. This detects publication failures but cannot undo
published content. Tag removal
through Pub also leaves cosign and PQC signatures in place, with no removal path
(rollback SOP). The
[BIB delivery contract](bib-configuration-spec.md#customer-delivery-channels)
specifies phase handling and the AAP precedent.

### Security inventory and maintenance

Agree and canary Product Security's inventory-ingestion contract before production:
product/update stream, SBOM location and disk/collection payload coverage. Verify
each released inventory reaches that service after publication. An OCI carrier,
CI-only SBOM or product CPE alone does not establish ongoing CVE monitoring. The
internal ImageRepository template registers a build-push SBOM webhook to Bombino
(Portal's disk repositories carry it); ask Product Security whether that or a
release-time path is the contract for EVPN's disk and collection payloads.
Reuse the approved inventory and existing services; see the [security-data
examples](prior-art.md#security-inventory-handoff).
Run package/payload vulnerability updates and maintenance releases through the
same gates. Record release, networking/QE, AWS cleanup, security, AAP and support
owners, rollback authority, evidence retention, and incident routing.

## Completion

Use the [delivery plan](delivery-plan.md#next-mergeable-work) for the next mergeable changes.

Done means every required artifact is traceable to the tested compatible set,
all applicable product gates passed, customer publication/installation works,
and upgrade, rollback and cleanup were exercised. Implementation acceptance
requires real target-cluster builds; this plan audit does not claim those ran.
