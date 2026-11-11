# EVPN Gateway Appliance (EGA) — release engineering delivery plan

Requirements were checked on 13 October 2026; collection CI was refreshed on 16 October.
CORENET-7507 is Closed; CORENET-7667 retains role tests, validation and publication work.
Source CI can proceed on reviewed inputs. Confirm responsibilities and resolve
Konflux product home, cluster and tenant (decisions 7–9), and payload inputs
(decision 10) for the bootable container (bootc) canary, the first trial build. AWS tests separately need
a test backend and identity (decision 11). Review directions for payload (10), metrics (16)
and the collection name (5) still need accountable approval and Jira corrections. Start productization
in parallel: product name approval (decision 2), the AMI channel (decision 13), stage
setup (decision 14) and product identity, including the Engineering ID (decision 17).
Publish the tested artifact set; released tags and signatures cannot be fully withdrawn.
Responsibilities remain proposed. See the [decision index](kickoff-decisions.md#decisions-at-a-glance)
and [dated story statuses](context.md#stories).

Jira acceptance criteria remain requirements. Decisions need an accountable owner,
date and evidence in [kickoff-decisions.md](kickoff-decisions.md).
The [canonical pipeline plan](pipeline-spec.md) and its
[completion checklist](pipeline-spec.md#completion) propose implementation and evidence;
this document proposes the work breakdown.

Proposed responsibilities: Networking owns behavior and topology; QE owns
qualification; Product owns scope and support. Confirm owners and dependencies.
Run production qualification alongside continuous integration and delivery implementation.

## Next mergeable work

Stable row IDs and gates follow the [pipeline sequence](pipeline-spec.md#sequence-only-block-work-on-inputs-it-needs).
Source checks on merged inputs can land before product import.
Each row waits only for the specific [decision input](kickoff-decisions.md#decisions-at-a-glance) it needs.
Proposed owners are PM, Engineering and ART for product home (7); Engineering,
the Konflux platform and releng for the cluster (8); and Engineering and the Konflux
platform for the canary (9). Networking, PM and Product Security are proposed for
payload inputs (10); QE, AWS, releng and management are proposed for test infrastructure (11).

| # | Change and where | Done when | Needs decisions | Gate |
| --- | --- | --- | --- | --- |
| 2 | **Source CI.** Add standard lint, then native product checks as reviewed inputs arrive; follow the [queue](ci-source.md#queue). | Meet the [verification contract](ci-source.md#how-to-add-a-check) and preserve useful coverage. | 4: CI; 5: product scope. | A |
| 1 | **Public import.** Import a reviewed prototype snapshot into `openshift/evpn-gateway-appliance`. Assign unsafe-input/packaging fixes; retain collection layout unless source ownership justifies splitting. | Pass the [import scan](source-audit.md#0-public-import) and manual RFC 1918 lab-address review. Record the source commit and fixers/tracked exceptions; do not wait for a [scanner replacement](ci-source.md#deferred). | 3: import; 5: scope/layout. | A |
| 6 | **Productization, in parallel.** Start name/Engineering ID approvals, ProdSec registration and export compliance ([path](productization.md)). Settle AMI channel, stage data/disk-CDN repository requests and matching stage objects. | Prove ordered stage publication, customer consumption and retry recovery. | 2, 13, 14, 17: identity/channel/stage. | C-stage |
| 3 | **Tenant/bootc canary.** Obtain the public-cluster tenant, Konflux GitHub App (DPP ticket), package access and multi-platform-controller (MPC) capacity. Onboard one non-releasing bootc Component. | Build reviewed source with provenance and an SBOM. | 7–10: home, cluster, canary, payload. | B |
| 4 | **Disk Components.** Add qcow2/raw after the source digest and BIB files exist. | Prove index/SBOM wiring, digest nudge, disk boots and target policy. | 9–10: canary/payload; 12: additional formats. | B |
| 5 | **Candidate tests.** Add required candidate-consistency and boot/lifecycle tests, including raw-to-AMI boot, as push-context Konflux IntegrationTestScenarios (ITSs). Use owned AWS identity: Konflux OIDC federation or an owned OpenShift CI cluster profile for Prow. Adapt the backend to complete push/manual Snapshots. | Gate the complete candidate; prove cleanup and retained evidence. | 11: backend/identity. | B, then C-stage |

Prioritize role validation and behavior (L5) and native image-build proof (L6) before
destination certification and scheduled link checks ([later priorities](ci-bootstrap-spec.md#later-sequence)).
These need reviewed source, approved inputs and qualified runners. Maintain tool-pin
extraction (L2) alongside tool updates; bot activation needs owner authorization.
A local build may precede tenant onboarding; it does not replace row 3’s canary.

## Story inventory

The 2026-10-01 review directed FRR and `frr-metrics` from Red Hat’s
`frr-rhel9` ([option A](pipeline-spec.md#runtime-payload-corenet-7505)), with
standalone operation and [EVPN metrics](pipeline-spec.md#metrics-corenet-74997504).
Payload and metrics decisions (10 and 16) still lack accountable ownership and approval.
The [2026-10-02 naming direction](kickoff-decisions.md#already-settled) is
`network.evpn_gateway`; Jira still says `redhat.evpn_migration`.
Confirm these directions and correct Jira, including CORENET-7505’s “approved upstream” wording.

| Story | Next proof |
| --- | --- |
| [CORENET-7499](https://redhat.atlassian.net/browse/CORENET-7499) — collection MVP | Validate real trunks, VMware port security, idempotent teardown and transport gating. Implement MTU modes, TCP MSS clamping and DF-bit enforcement. Replace `frr_exporter` under decisions 10/16. Package the collection and publish it to interim internal Automation Hub. |
| [CORENET-7500](https://redhat.atlassian.net/browse/CORENET-7500)–[CORENET-7503](https://redhat.atlassian.net/browse/CORENET-7503) — transports/HA | Implement Site-to-Site VPN (7500 has no description; task breakdown §2.1 puts Libreswan on the appliance), transport preflight (CORENET-7501 uses a transit VIF per the 2026-10-01 review), all-active multihoming (CORENET-7502) and relay high availability (HA, 7503). |
| [CORENET-7504](https://redhat.atlassian.net/browse/CORENET-7504) — observability | Version dashboards and alerts. Use `frr-metrics` for BGP/BFD and the proposed EVPN additions for VNI/MAC views (16). Series and VTEP/DF alerts remain open; DX/VPN panels need CloudWatch. |
| [CORENET-7505](https://redhat.atlassian.net/browse/CORENET-7505) — images | Pin native-build inputs by digest and record Red Hat payload evidence (10). Node-exporter, the RHEL base and package access remain open. Assign update owners for bases, bootc-image-builder (BIB), payloads and runtime pulls. |
| [CORENET-7506](https://redhat.atlassian.net/browse/CORENET-7506) — appliance CI | Prove a non-releasing bootable-container (bootc) canary, digest-triggered qcow2/raw builds, and vmdk/ova if vSphere is supported. Produce substantive software bills of materials (SBOMs), provenance and platform metadata. Import/boot raw as an AMI; gate CI → stage → production. |
| [CORENET-7507](https://redhat.atlassian.net/browse/CORENET-7507) / [CORENET-7667](https://redhat.atlassian.net/browse/CORENET-7667) — collection CI | 7507 is Closed with ansible-lint/yamllint complete (2026-10-16). 7667 needs Molecule for every shipped role, native VNI/ASN/transport argument/preflight validation with runtime negative cases, tarball build/clean install, and the tested `MANIFEST.json` digest carried to approved Hub/Galaxy publication. |
| [CORENET-7705](https://redhat.atlassian.net/browse/CORENET-7705) — candidacy | Complete the accurate candidate checklist, docs/ownership (#28), production lint (#30 merged; variable naming remains), repeatable sanity/CI evidence and authorized Hub upload ([owner gates](ansible-validated-content-plan.md)). |
| [CORENET-7508](https://redhat.atlassian.net/browse/CORENET-7508) — integration | Run containerlab’s appliance/relay/workload topology from the appliance image. Configure it through `deploy.yml` in a test execution environment (EE), then run the collection health check. Entry point: runner-independent `test/e2e/run.sh`. Shipped: eBGP across three autonomous systems (AS) reaches Established, Type-2/3 routes exchange and bidirectional L2 works. Add explicit pytest/testinfra assertions; failures and skips must fail CI. Defer VNI isolation (unbuilt; planned expected failure pending its model), internet-mode MTU/MSS (CORENET-7514) and exporter/metrics (7504). |
| [CORENET-7509](https://redhat.atlassian.net/browse/CORENET-7509) — AAP | Apply deploy, add-stretch, health-check and upgrade templates as code to disposable AAP. Validate surveys, webhook GitOps, RBAC and production approval. |
| [CORENET-7510](https://redhat.atlassian.net/browse/CORENET-7510) — upgrade/rollback | Test pre/post health, serial HA peer upgrades, automatic rollback after failed validation, BGP recovery after reboot and restoration of the prior image. |
| [CORENET-7511](https://redhat.atlassian.net/browse/CORENET-7511) — hardening | Qualify supported FIPS-compatible BGP authentication, automated SSH key rotation, FIPS on image-mode RHEL, required-peer access restrictions and bridge exposure. |
| [CORENET-7512](https://redhat.atlassian.net/browse/CORENET-7512)–[CORENET-7520](https://redhat.atlassian.net/browse/CORENET-7520) — QE | Validate frr-k8s relay peering (7512), multiple VNIs/day-2 stretch (CORENET-7513), internet MTU/MSS (CORENET-7514), standalone VTEP retirement and production/test collection separation (CORENET-7515; started, on-prem simulation extracted to `network.evpn_gateway_test`), end-to-end L2 (CORENET-7516), multi-AS eBGP (CORENET-7517), MAC mobility (CORENET-7518), recovery/scale (CORENET-7519) and each transport (7520). |
| [CORENET-7521](https://redhat.atlassian.net/browse/CORENET-7521) — docs | Document DX, VPN and development-only WireGuard, operations, upgrade, rollback, troubleshooting, migration, DX qualification, internet limits and HA deployment. |
| [CORENET-7522](https://redhat.atlassian.net/browse/CORENET-7522) — publication | Publish the exact tested set: collection pinned to its qualified appliance release, qcow2, AMI, component containers through existing Red Hat distribution, dashboards, alerts and docs. Prove stage, customer readback and a partial-publication ledger. |
| [CORENET-7523](https://redhat.atlassian.net/browse/CORENET-7523) — support | Record supported OCP/AWS-region/FRR/transport combinations, on-prem environments, WireGuard/reduced-MTU limits, and per-transport bandwidth/operational limits. |
| [CORENET-7524](https://redhat.atlassian.net/browse/CORENET-7524) — reviews | Complete appliance/Ansible security review, throughput/latency/convergence baselines, and release notes with support boundaries and limitations. |

## Deliverables

The [proposed object inventory](source-evidence.md#delivery-object-inventory) allocates
source, collection and test interfaces to the product repository, tenant and managed
release objects to `konflux-release-data`, and Prow jobs to `openshift/release`.
Add optional Components only for a product requirement. Use a collection carrier only
if needed; a tenant-only collection release pipeline need not have a ReleasePlanAdmission (RPA).

Use [prior art](prior-art.md) for concrete files and [examples](examples/README.md)
for real YAML.

## KRD mechanics

Konflux release data (KRD) `8c18efee29` was checked against its `AGENTS.md`, tests and tenant scripts.
Submit tenant infrastructure and managed release configuration as separate changes.
Releng must approve constraint changes; teams can self-approve RPAs within those
constraints. Never guess team, cluster, registry or pipeline values, or copy another
product's IDs, secret paths, task digests or policy exclusions as EVPN defaults.
Follow the [checked procedures and SOPs](source-evidence.md#krd-configuration-procedures).
