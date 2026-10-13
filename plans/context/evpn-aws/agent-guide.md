# Guide for coding agents

Read this before generating EVPN CI/CD configuration from these documents.
Use the table below to open only the parts your task needs. Use
[`examples/`](examples/README.md) for real YAML. The directory is large,
so do not load it whole; prefer the table.

## Which part to read for which task

[`pipeline-spec.md`](pipeline-spec.md) controls the release sequence; skim its
headings and read the sections a task touches rather than the whole plan.
[`source-evidence.md`](source-evidence.md) and [`prior-art.md`](prior-art.md) are
ledgers of checked revisions and reasons (about 130 KB together): open the section a
spec links to, not the files front to back.

| Task | Read |
| --- | --- |
| Scope, status, who decides what | [context](context.md), [decisions](kickoff-decisions.md), [delivery plan](delivery-plan.md) |
| Import the prototype into this repository | [source audit §0](source-audit.md#0-public-import), then [source audit](source-audit.md) |
| Bootc Containerfile, payload, FIPS | [Containerfile contract](containerfile-refactor-spec.md), [runtime payload](pipeline-spec.md#runtime-payload-corenet-7505) |
| Disk Components (qcow2, raw, vmdk) and BIB wrappers | [task baseline](bib-configuration-spec.md#verified-task-baseline), [wiring](bib-configuration-spec.md#repository-and-component-wiring), [policy and package access](bib-configuration-spec.md#enterprise-contract-and-package-access), [tenant examples](examples/README.md) |
| Merge requests to `konflux-release-data` (tenant, RPA, constraint, CODEOWNERS) | [KRD mechanics](delivery-plan.md#krd-mechanics), [release examples](examples/README.md) |
| Konflux tenant, nudges, candidate Snapshot | [artifact graph](pipeline-spec.md#artifact-graph-and-candidate-integrity), [nudging](pipeline-spec.md#nudging), [Konflux checks](ci-bootstrap-spec.md#konflux-implementation-checks) |
| Implement or select the next CI PR | Use the [source-CI queue](ci-source.md#priority-after-the-first-batch); select ready maintained inputs and open the chosen packet |
| Rebase tool pins or CI-image changes | [Pending runner migration](ci-source.md#pending-test-image-migration); repository #8/#12 and release#86670 merged; use `Dockerfile.ci`/`rules.mk`, and keep old build-root proof distinct from new-runner evidence |
| Split a source check into another job, only when justified | [Where a check runs](ci-source.md#where-a-check-runs), then [native job procedure](ci-source.md#step-7b--the-named-yaml-prow-job); cheap offline checks use existing verify |
| Preserve the merged public-safety pipeline repair | [Step 0a repair and proof](ci-source.md#first-implementation-pr--step-0a); #9 propagates failed selection; independent of new lint targets |
| Add shell lint | [ShellCheck qualification](ci-source.md#step-8--shell-lint-with-a-single-tool-pin); retained CI wrapper now, reviewed product scripts later |
| Add Markdown lint | [Markdown packet](ci-source.md#steps-5-to-8--documentation-and-shell-hygiene): runtime, literal inputs and verification |
| Add native credential lint | [Step 1s](ci-source.md#step-1s--native-credential-lint-before-scanner-migration); later bounded provider coverage, retain public-safety helper |
| Add spelling | [Codespell qualification](ci-source.md#steps-5-to-8--documentation-and-shell-hygiene); optional, with config and unchanged-source proof |
| Prepare native dependency updates | [Build-root extraction](ci-bootstrap-spec.md#build-root-update-extraction); prepare with tool maintenance when useful; owner-authorized bot activation later |
| Add Python lint | [Ruff qualification](ci-source.md#step-15--python-lint-with-ruff); three retained CI helpers are maintained source |
| Add or change a source CI check (Prow, Make targets) | [First batch review order](ci-source.md#review-order-for-the-first-batch), then the step's specification; [backlog and dependencies](ci-source.md#backlog-and-dependencies), [what makes a CI pull request correct](ci-source.md#what-makes-a-ci-pull-request-clearly-correct) |
| Add standard Containerfile lint | [Hadolint packet](ci-source.md#step-13--lint-the-existing-ci-dockerfile); qualify active `Dockerfile.ci`, then reviewed product Containerfiles; independent of packaging |
| Validate authored systemd units | [Image validation](containerfile-refactor-spec.md#required-outcomes); native systemd verifier against the selected image, then paired lifecycle behavior; no unit parser |
| Add collection packaging smoke | [One-workspace native recipe](ci-source.md#collection-artifact-ownership-in-one-recipe), [isolation](ci-source.md#installed-role-isolation-proof), [manifest inclusions](ci-source.md#manifest-inclusion-proof) |
| Add Ansible lint | [Offline Galaxy closure](ci-source.md#step-12a--qualify-the-galaxy-ci-closure), then [native profile and safety review](ci-source.md#steps-9-to-12--the-collection) |
| Later source checks: collection, image, then links/scanner migrations | [Later source-check specifications](ci-source.md#later-source-checks); open the selected step and qualify its inputs without expanding the first batch |
| Later CI: tide and Konflux contexts, collection publication, GitHub Actions | [required source checks](ci-bootstrap-spec.md#required-source-checks), [tide and Konflux contexts](ci-bootstrap-spec.md#tide-and-konflux-contexts), [collection artifacts](ci-bootstrap-spec.md#collection-and-ee-artifacts) |
| Start bounded role tests and native image builds | [Later priorities](ci-bootstrap-spec.md#later-sequence), then [role test placement](ci-bootstrap-spec.md#test-placement); before destination certification; local build needs approved source/inputs/runner, Konflux extension needs the tenant |
| Integration tests, AWS test infrastructure | [gates and test infrastructure](pipeline-spec.md#3-integration-gates-and-test-infrastructure), [disk validation and AWS lifecycle](bib-configuration-spec.md#disk-validation-and-aws-lifecycle), [test placement](ci-bootstrap-spec.md#test-placement) |
| Release objects and customer channels | [delivery channels](bib-configuration-spec.md#customer-delivery-channels), [AMI channel](bib-configuration-spec.md#ami-channel), [promotion](pipeline-spec.md#4-promotion-and-operation), [release examples](examples/README.md), [productization](productization.md) |
| MTU, transports, OCP EVPN behavior | [networking handoff](networking-spec.md), [primer](evpn-primer.md) |
| Which existing example to reuse | [prior art](prior-art.md#choose-the-example-by-delivery-problem) |

## Sources of truth

- **Requirements** are the acceptance criteria of CORENET-7498's children. Three of them
  conflicted with product or AWS facts: 7505's "approved upstream" images, 7501's "private VIF and
  TGW associations" and 7504's VNI/MAC views. The 2026-10-01 review proposed resolutions
  ([record](kickoff-decisions.md#already-settled)): a TGW-associated DX gateway needs a transit
  VIF, while 7505/7504 follow the recorded payload direction. Its accountable owner/approvals
  and Jira corrections remain pending. Surface conflicts before implementation; do not treat
  an ownerless review direction as approval or silently override Jira criteria.
- **Decisions** exist only when recorded in the decision list with owner and date.
  Everything else in these documents is a proposal.
- **Implementation facts** carry a repository, revision and path. Recheck them
  before relying on one; a merged definition does not prove the deployed version.
  Use a commit SHA in GitHub blob/tree evidence links and keep the release version in prose;
  the current pin helper skips named tags ([qualified gap](ci-source.md#what-makes-a-ci-pull-request-clearly-correct)).

## Verified facts that are easy to get wrong

| Topic | Fact | Evidence |
| --- | --- | --- |
| Repository | Canonical source is public `github.com/openshift/evpn-gateway-appliance` (created 2026-09-28). It holds these documents, the `Makefile` and `Dockerfile.root`; product source arrives in reviewed pieces (open pull requests for the collection and the image sources). Import a reviewed snapshot; never push the internal repository's history | DPP-22292; [source audit](source-audit.md#0-public-import) |
| Source CI | Prow runs `make verify OFFLINE=1`; Tide derives the required context from its unconditional presubmit. The merged runner uses PR-built `Dockerfile.ci`; tool installation and enforcement share a feature PR. Recheck rollout evidence; positive execution does not qualify the negative merge boundary | [source CI](ci-source.md#step-0--the-verify-test); [native context policy](ci-bootstrap-spec.md#tide-and-konflux-contexts); review of #3, 2026-10-02 |
| Tenant | No approved EVPN tenant/cluster is recorded here. `bgp-cloud-connector-tenant` on `kflux-prd-rh02` is the networking org's precedent; recheck EVPN onboarding with its owner | CORENET-7409 |
| Policy | Start an EVPN ECP as a copy of `registry-standard` (or `-stage`) with `konflux-release-data/derived-from`. Reviewed KRD roots exclude `cve.cve_blockers`; verify the effective EVPN policy and deployed enforcement before relying on CVE blocking. EVPN/ProdSec vulnerability acceptance remains required ([evidence](source-evidence.md#2-green-status-is-not-complete-release-evidence)) | KONFLUX-7113, KONFLUX-15693; [example](examples/release/registry-standard-ecp.yaml) |
| Bootc registry | Customers pull the bootc image from `registry.redhat.io` (authenticated) through `rh-advisories`; it is the appliance update source (7506, 7510). AppSRE's onboarding script and its public-image flags apply only to AppSRE's own tenant and do not apply here | [BGP CC stage RPA](examples/release/bgp-cc-stage-rpa.yaml) |
| AMI | The checked catalog's managed AMI publisher is `push-disk-images-to-marketplaces`, and the checked KRD RPAs using it are Marketplace listings. Its `oras pull` has no `--platform`, so a multi-architecture index can publish the wrong architecture silently. The channel is an open decision; RHEL accepted a CDN download alone for its AWS CVM Tech Preview | [AMI channel](bib-configuration-spec.md#ami-channel) |
| FRR payload | OCP's `frr-rhel9` carries FRR and FIPS-capable `frr-metrics`; there is no separate OCP frr-k8s image. The checked 4.23/5.x exporter needs Kubernetes; standalone and EVPN-metrics changes remain work. The [review direction](kickoff-decisions.md#already-settled) needs its owner/approvals; recheck 5.x publication and PR #6's host-RPM proposal | [payload evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs) |
| ITS resolvers | Merged webhook code limits the `url`/`repo`/`org` requirement to Git resolvers (STONEINTG-1586, Closed). Verify bundle admission on the selected cluster; pin release-gating test pipelines to an approved revision | [webhook source](https://github.com/konflux-ci/integration-service/blob/2508848c0ee92ee1896de755ea38b586070348de/internal/webhook/v1beta2/integrationtestscenario_webhook.go) |
| PR trust | Pipelines-as-Code runs PR pipelines without approval for any `openshift` org member, collaborator, author with branch push access or `OWNERS` entry, so PR-triggered pipelines and component-context ITSs must never mount AWS, lab or publishing credentials | [authorization rules](https://pipelinesascode.com/docs/guides/running-pipelines/) |
| Test status | The checked ITS evaluator can accept absent `TEST_OUTPUT`, `SKIPPED` and `WARNING`; optional scenarios are excluded from the required verdict. Release gates need named suites and evidence | [pipeline plan](pipeline-spec.md#3-integration-gates-and-test-infrastructure) |
| Tekton input | Tekton substitutes parameters without escaping. Pass values through environment variables or arguments; keep nontrivial logic in tested scripts | [Tekton variables](https://tekton.dev/docs/pipelines/variables/) |
| Collection dependency files | The first build/install smoke checks role content, not controller dependency closure. Native Builder introspection supports declared relative paths under `meta/` and rejects missing declared files; qualify it later against the installed artifact, with EE execution for compatibility | [Qualified native proof](ci-bootstrap-spec.md#collection-and-ee-artifacts) |
| Collection install smoke | Use an empty working directory and explicit install path, disable Python-path collection discovery and select a minimal temporary `.cfg`. Otherwise a wrong artifact can borrow all expected roles from an ambient collection | [Qualified native isolation proof](ci-source.md#installed-role-isolation-proof) |
| Collection integrity | Native install checks payloads against FILES but omits its checksum against MANIFEST. Reuse native offline verification and compare the verified manifest to the independently retained tested digest; offline verification alone trusts a locally rewritten manifest | [Core 2.21.4 host controls and source](ci-bootstrap-spec.md#collection-content-integrity) |
| Collection build | `build_ignore` is a deny list with no negation (`*` plus `!roles` builds an empty tarball), so new files ship by default on that path. Prefer the builder's explicit `manifest` inclusions plus required-path assertions ([proof](ci-source.md#manifest-inclusion-proof)). The measured rebuilds changed tarball bytes but not `MANIFEST.json`. galaxy-importer hard-fails on missing `repository`, `requires_ansible` and role READMEs but only warns about undeclared collections | [measured behavior](ci-bootstrap-spec.md#measured-collection-build-and-import-behavior) |
| Input validation | Syntax checking and linting do not execute role validation. Reuse native argument specs and role preflight assertions, with runtime negative cases proving rejection before host change; no second schema/validator for the same rules | [qualified native proof](ci-bootstrap-spec.md#test-placement) |
| Bootc lint | `bootc container lint --fatal-warnings` fails the unmodified CentOS Stream 9 base on `var-tmpfiles`, flags `/var/run/frr` content as `nonempty-run-tmp`, and accepts a misspelled `kargs.d` argument, so it cannot replace a FIPS assertion | [lint coverage](containerfile-refactor-spec.md#required-outcomes) |
| OCP tests | The OTE binary silently drops EVPN specs unless the cluster has the EVPN gate, FRR provider, local gateway mode and an external FRR container. Require a nonzero EVPN case count | [OTE evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs) |

## Output rules

- Follow the [source-CI queue](ci-source.md#priority-after-the-first-batch). Preserve working-tree
  checks and existing public-safety/link coverage; do not hide local defects with a HEAD-only export.
- Before adding custom code, check the [maintained tools](ci-bootstrap-spec.md#use-maintained-tools-keep-custom-checks-small).
  Record uncovered rules, ownership and glue in the [budget](ci-source.md#custom-code-budget).
  For artifact selection, start with the builder's [manifest support](ci-source.md#manifest-inclusion-proof);
  it needs `distlib` and required-content assertions.
- CI changes follow the [review rules](ci-source.md#what-makes-a-ci-pull-request-clearly-correct)
  and [proof scope](ci-source.md#proof-recipe). Add targets as direct `check` prerequisites
  in `rules.mk`; preserve `verify: check`. Include required tool pins in the same feature PR,
  using atomic commits when useful. Use NUL-delimited Git filenames and literal arguments.
  Extra jobs need a measured reason; replacement checks must preserve existing coverage.
- Never copy another product's names, product IDs, CPEs, secrets, service
  accounts, repository paths, feature-branch revisions or policy exclusions.
  Leave clearly marked placeholders for values the decision list has not settled.
- For a selected scanner/history migration, use the packet's
  [coverage](ci-source.md#step-1--scan-tracked-files-with-gitleaks) and
  [disclosure](ci-source.md#scanner-redaction-proof) contracts.
- Keep matched credentials/private terms out of public logs and reports. Use the
  [change-specific proof scope](ci-source.md#proof-recipe); local evidence does not establish
  deployed Prow behavior. Private fixtures and detailed reports stay outside the repository.
- Resolve task bundles and images to digests at generation time; keep the
  human-readable version beside each digest.
- Do not use AppSRE (`app-interface`) onboarding scripts or pipelines. Follow the
  [product-channel contracts](bib-configuration-spec.md#customer-delivery-channels);
  AMI and collection destinations remain open decisions.
- Keep lab-only material (Terraform, WireGuard defaults, inventories) out of shipped
  artifacts, and keep customer data and credentials out of logs and public results.
- This repository is public. Do not commit raw Jira exports, internal chat, customer or
  support material, credentials, private lab inventories or account IDs; cite internal
  sources by ticket key or link and summarize the finding. Run
  `make check OFFLINE=1` before committing and again before pushing.
