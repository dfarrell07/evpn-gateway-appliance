# EVPN Gateway Appliance (EGA)

EVPN Gateway Appliance (EGA) enables the use of EVPN with OpenShift in public clouds.

This directory is the CI/CD, release-engineering and delivery plan for EGA: how the
appliance image, its disk images and AMI, and the Ansible collection are built, tested,
published and supported. It is not the product design (the prototype's own `docs/` hold
that) and it makes no support promise.

**Status: proposed design, merged on 2026-10-01 after a first review.** The Networking
maintainers gave the artifact graph a quick look and found it reasonable as far as their current
knowledge goes. They took the FRR payload decision, settled 7501's wording, assigned decisions 7,
8 and 13 to an action item and left the proposed responsibilities for a later look ([decision
record](kickoff-decisions.md#already-settled)). Sources and Jira were rechecked on 2026-09-29 and
spot-checked again on 2026-09-30 and 2026-10-01 ([scope of the
checks](source-evidence.md#scope-and-confidence)). On 2026-10-06 the source-CI plan was rewritten
as a short ordered list of small pull requests ([source CI](ci-source.md)) after the maintainers
merged `make check` and the CI build image and chose Prow, Make targets and the collection name
`network.evpn_gateway`; the longer CI contract was kept for later work.
These documents define implementation work and acceptance evidence; they do not establish
product support, assigned ownership or a completed release.

Links between documents are relative, and source references identify repositories, revisions
and paths. Internal Jira, GitLab and private GitHub links need Red Hat access; the finding each
supports is summarized in the text.

The proposal in brief:

- Bring a reviewed copy of the internal prototype into the new public
  [`openshift/evpn-gateway-appliance`](https://github.com/openshift/evpn-gateway-appliance)
  repository (DPP-22292), now arriving in pieces (the collection and the image sources are open
  pull requests), and run source CI there with OpenShift CI (Prow) as the merge gate, one small
  check per pull request ([source CI](ci-source.md)). GitHub Actions is optional and off by
  default in the organization.
- Build one RHEL bootc image in Konflux and derive the qcow2 and raw/AMI artifacts
  that CORENET-7506/7522 require from its digest. Replace the prototype's community
  FRR and exporter images with Red Hat builds: FRR and `frr-metrics` come from OCP's
  `frr-rhel9` image (decided 2026-10-01; the exporter's source is open), which also rewrites
  CORENET-7505's "approved upstream" wording.
- Publish the Ansible collection from a GitHub release to Automation Hub with the
  reusable workflow other Red Hat collections use, bound to the tested set by its
  `MANIFEST.json` digest.
- Gate release on required Konflux tests of a complete candidate Snapshot, then
  publish that exact set per channel, stage first, with customer readback.
- Start long-lead productization now, adapting BGP Cloud Connector's completed
  operator template (CORENET-7400) as the [productization path](productization.md)
  shows.

Work starts with the public import, source CI and non-releasing builds; production
requires the agreed support matrix and qualification evidence.

## Start here

| Document | Purpose |
| --- | --- |
| [Delivery plan](delivery-plan.md) | CI/CD work breakdown and next mergeable changes |
| [Source CI](ci-source.md) | The first CI pull requests in order, each with its tool, proof and blocker |
| [Pipeline plan](pipeline-spec.md) | Controlling artifact graph, gate sequence and release acceptance |
| [Decisions](kickoff-decisions.md) | A one-table index of the 19 decisions and their status, then details organized by the first gate they block |
| [Productization](productization.md) | Approvals, Engineering ID and ProdSec steps with measured lead times |
| [Project context](context.md) | Scope, a map of the prototype, Jira requirements and repository map |
| [Agent guide](agent-guide.md) | Rules, verified facts and a task-to-document reading map for coding agents |
| [Examples](examples/README.md) | Real Konflux YAML with provenance, and what not to copy |

Short on time: read this page, the [decision index](kickoff-decisions.md#decisions-at-a-glance)
and the [delivery plan](delivery-plan.md), then open the rest by task through the
[agent guide's reading map](agent-guide.md#which-part-to-read-for-which-task).

Still to confirm: the proposed responsibilities, the product home (team tenant or ART), the
public Konflux cluster it implies and the AMI channel (decisions 7, 8 and 13, assigned as an
action item on 2026-10-01; see the [decision
index](kickoff-decisions.md#decisions-at-a-glance)). Decision 10 is settled for FRR and
`frr-metrics` only. Channel owners, Product and QE can resolve stage/production decisions in
parallel. Record accepted decisions in the decision list.

## Implementation contracts

| Document | Purpose |
| --- | --- |
| [CI bootstrap](ci-bootstrap-spec.md) | The contract for CI beyond the first steps: collection publication, test adapters and Konflux onboarding checks |
| [Containerfile](containerfile-refactor-spec.md) | Bootc inputs, source delivery, filesystem and runtime lifecycle |
| [BIB and delivery](bib-configuration-spec.md) | Disk task wiring, AWS tests and customer publication |
| [Source findings](source-audit.md) | Public-import blockers and open defects at the inspected prototype revision |
| [Networking handoff](networking-spec.md) | Source gaps and interfaces to networking/QE qualification |

[Prior art](prior-art.md) identifies reusable code and its limits;
[source evidence](source-evidence.md) records checked revisions and the reasons
for the plan's key decisions. The [EVPN primer](evpn-primer.md) is background.

## CI/CD terms used here

| Term | Meaning in this plan |
| --- | --- |
| Component / Snapshot | A buildable artifact / the selected set of Component image references |
| ITS | IntegrationTestScenario: selects and runs tests for Snapshots |
| PaC / nudge | Pipelines as Code / an automated dependency-update PR |
| RP / RPA | Tenant ReleasePlan / managed ReleasePlanAdmission |
| ECP / Conforma | EnterpriseContractPolicy / its verification tooling |
| KRD | `konflux-release-data`, the GitOps repository for tenants and release objects |
| BIB / MPC | Bootc Image Builder / Multi-Platform Controller for remote build capacity |
| OTE | OpenShift Tests Extension, the binary that carries OVN-K's OpenShift e2e suites |
| EE | Ansible Execution Environment |
| GCL | Global Candidate List: integration-service's per-Application record of each Component's latest successful build, which automatic Snapshots draw from |
| CEL | Common Expression Language, used in Pipelines-as-Code annotations to choose which events and changed paths trigger a build |
| MintMaker / Hermeto | Konflux's Renovate-based dependency updater / its prefetcher for hermetic builds |
| MAPT / tmt / Testing Farm | Multi Architecture Provisioning Tool (cloud VMs for tests) / Test Management Tool / the Red Hat service that runs tmt plans |
| ART | OpenShift's Automated Release Tooling team, which builds OCP images from `ocp-build-data` |
| CNO | OpenShift Cluster Network Operator |
| Pyxis / Cicada / Pulp / CGW | Red Hat's content metadata catalog / configuration-as-code for delivery repositories (`pyxis-repo-configs`) / the repository service behind disk downloads / Content Gateway, the customer download pages |
| StArMap / Bombino | The per-component mapping of images to marketplace listings, regions and accounts (`starmap:` in an RPA) / the SBOM ingestion endpoint that image repositories notify on push |
| TGW / DX / VIF | AWS Transit Gateway / Direct Connect / a Direct Connect virtual interface (private, transit or public) |
| ESI / DF | EVPN Ethernet Segment Identifier (multihoming) / the designated forwarder that sends BUM traffic for a segment |
| CUDN | ClusterUserDefinedNetwork; more EVPN terms are in the [primer](evpn-primer.md) |
| EUS / RHSM | RHEL Extended Update Support streams (for example `rhel9-eus`) / Red Hat Subscription Manager entitlements for RPM access |

## Maintaining the plan

Update the controlling plan and its focused contract together. Record a decision's
owner, date and evidence in the decisions document when it is agreed; role names
are proposed responsibilities until accepted. Jira acceptance criteria are the
requirements; where they conflict with product or AWS facts, the plan names the
conflict and its owner rather than silently choosing. Cite the exact source
revision for implementation behavior, and distinguish merged code, deployed
capability and successful product qualification.

Keep raw issue exports, customer/support material, credentials and private lab
inventories out of this contribution; use synthetic fixtures for public examples
and CI evidence. Keep environment-specific IDs, credentials and executable release
configuration in their implementation repositories. Jira status is a dated
observation; editing these plans does not assign or update Jira work.

Changes land through pull requests approved by an `OWNERS` entry. The Prow onboarding
([openshift/release #86165](https://github.com/openshift/release/pull/86165)) defines the
`verify` test and, once it merges, its tide query for `main` requires the `approved`, `lgtm`,
`jira/valid-reference` and `verified` labels, so give pull requests a title that starts with a valid
Jira key and expect to need `/verified`. On this repository's first pull request (2026-09-30) the
Jira bot also warned that the referenced story had no target version for `main` (it expected
5.1.0); the label was still applied, and the story's owner sets the version.

Run `make check` before committing and again before pushing; `make verify` is the same target and
what the Prow `verify` test runs (`make verify OFFLINE=1`). Today it runs `gitleaks` over the files
a commit could hold (tracked and new, not gitignored; rules in `.gitleaks.toml`, and a
`gitleaks:allow` comment on a line accepts a known false positive) and the Python checkers in
`tools/` (links and anchors, pinned revisions, plan snippets). `OFFLINE=1` skips the checks that
need the network and an authenticated `gh`, and `TERMS=path` also screens for names in a private
list kept outside the repository. The [next CI steps](ci-source.md#the-sequence) scan the commits a
push would publish and their messages, and replace the Python checkers with `lychee`; until then the
scan does not read history or commit messages, so keep customer, support and internal material out
of both. `plans/context/evpn-aws/tools/jira-status.py` lists the status of every Jira key the plans
cite (it needs an authenticated `acli`).
