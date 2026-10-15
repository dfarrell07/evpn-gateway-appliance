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
spec links to, not the files front to back. The [tool notes](ci-source.md#tool-notes) record
observed CI-tool behavior with versions and pinned sources. Treat all of these as evidence to
recheck and extend with your own research, not as instructions.

| Task | Read |
| --- | --- |
| Scope, status, who decides what | [context](context.md), [decisions](kickoff-decisions.md), [delivery plan](delivery-plan.md) |
| Import the prototype into this repository | [source audit §0](source-audit.md#0-public-import), then [source audit](source-audit.md) |
| Bootc Containerfile, payload, FIPS | [Containerfile contract](containerfile-refactor-spec.md), [runtime payload](pipeline-spec.md#runtime-payload-corenet-7505) |
| Disk Components (qcow2, raw, vmdk) and BIB wrappers | [task baseline](bib-configuration-spec.md#verified-task-baseline), [wiring](bib-configuration-spec.md#repository-and-component-wiring), [policy and package access](bib-configuration-spec.md#enterprise-contract-and-package-access), [tenant examples](examples/README.md) |
| Merge requests to `konflux-release-data` (tenant, RPA, constraint, CODEOWNERS) | [KRD mechanics](delivery-plan.md#krd-mechanics), [release examples](examples/README.md) |
| Konflux tenant, nudges, candidate Snapshot | [artifact graph](pipeline-spec.md#artifact-graph-and-candidate-integrity), [nudging](pipeline-spec.md#nudging), [Konflux checks](ci-bootstrap-spec.md#konflux-implementation-checks); onboarding is blocked on decisions 7–9 ([delivery plan](delivery-plan.md#next-mergeable-work)), so draft against placeholders |
| Prepare native dependency updates | [Build-root extraction](ci-bootstrap-spec.md#build-root-update-extraction); prepare with tool maintenance when useful; owner-authorized bot activation later |
| Add or change a source CI check (Make target, tool pin, Prow) | [How to add a check](ci-source.md#how-to-add-a-check), then the [queue](ci-source.md#queue) and [tool notes](ci-source.md#tool-notes); scanner/link replacements are [deferred](ci-source.md#deferred) |
| Fix a source-audit defect (for example the FRR lifecycle mismatch) | The [source audit](source-audit.md) row, then the contract it links; if the fix chooses a payload (decision 10), surface that choice instead of making it |
| Validate authored systemd units | [Image validation](containerfile-refactor-spec.md#required-outcomes); native systemd verifier against the selected image, then paired lifecycle behavior; no unit parser |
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
  the current pin helper skips named tags ([limits](ci-source.md#where-things-stand)).

## Verified facts that are easy to get wrong

| Topic | Fact | Evidence |
| --- | --- | --- |
| Repository | Canonical source is public `github.com/openshift/evpn-gateway-appliance` (created 2026-09-28). It holds these documents, the Make/CI image entry points and the Ansible collection (`ansible/`, merged in #7); the image sources are open pull requests (#16, opened 2026-10-15; #6 is on hold). Import a reviewed snapshot; never push the internal repository's history | DPP-22292; [source audit](source-audit.md#0-public-import) |
| Source CI | Prow runs `make verify OFFLINE=1`; Tide requires the contexts of the two unconditional presubmits, `ci/prow/images` and `ci/prow/verify`. The runner is built from the PR's own `Dockerfile.ci`, so a tool pin and its first check share a PR. Draft PRs get no presubmits until `/test all` | [source CI](ci-source.md#where-things-stand); [native context policy](ci-bootstrap-spec.md#tide-and-konflux-contexts); review of #3, 2026-10-02 |
| Tenant | No approved EVPN tenant/cluster is recorded here. `bgp-cloud-connector-tenant` on `kflux-prd-rh02` is the networking org's precedent; recheck EVPN onboarding with its owner | CORENET-7409 |
| Policy | Start an EVPN ECP as a copy of `registry-standard` (or `-stage`) with `konflux-release-data/derived-from`. Reviewed KRD roots exclude `cve.cve_blockers`; verify the effective EVPN policy and deployed enforcement before relying on CVE blocking. EVPN/ProdSec vulnerability acceptance remains required ([evidence](source-evidence.md#2-green-status-is-not-complete-release-evidence)) | KONFLUX-7113, KONFLUX-15693; [example](examples/release/registry-standard-ecp.yaml) |
| Bootc registry | Customers pull the bootc image from `registry.redhat.io` (authenticated) through `rh-advisories`; it is the appliance update source (7506, 7510). AppSRE's onboarding script and its public-image flags apply only to AppSRE's own tenant and do not apply here | [BGP CC stage RPA](examples/release/bgp-cc-stage-rpa.yaml) |
| AMI | The checked catalog's managed AMI publisher is `push-disk-images-to-marketplaces`, and the checked KRD RPAs using it are Marketplace listings. Its `oras pull` has no `--platform`, so a multi-architecture index can publish the wrong architecture silently. The channel is an open decision; RHEL accepted a CDN download alone for its AWS CVM Tech Preview | [AMI channel](bib-configuration-spec.md#ami-channel) |
| FRR payload | OCP's `frr-rhel9` carries FRR and FIPS-capable `frr-metrics`; there is no separate OCP frr-k8s image. The checked 4.23/5.x exporter needs Kubernetes; standalone and EVPN-metrics changes remain work. The [review direction](kickoff-decisions.md#already-settled) needs its owner/approvals; recheck 5.x publication, #16's bound OCP 4.22 images and #6's host-RPM proposal (on hold) | [payload evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs) |
| ITS resolvers | Merged webhook code limits the `url`/`repo`/`org` requirement to Git resolvers (STONEINTG-1586, Closed). Verify bundle admission on the selected cluster; pin release-gating test pipelines to an approved revision | [webhook source](https://github.com/konflux-ci/integration-service/blob/2508848c0ee92ee1896de755ea38b586070348de/internal/webhook/v1beta2/integrationtestscenario_webhook.go) |
| PR trust | Pipelines-as-Code runs PR pipelines without approval for any `openshift` org member, collaborator, author with branch push access or `OWNERS` entry, so PR-triggered pipelines and component-context ITSs must never mount AWS, lab or publishing credentials | [authorization rules](https://pipelinesascode.com/docs/guides/running-pipelines/) |
| Test status | The checked ITS evaluator can accept absent `TEST_OUTPUT`, `SKIPPED` and `WARNING`; optional scenarios are excluded from the required verdict. Release gates need named suites and evidence | [pipeline plan](pipeline-spec.md#3-integration-gates-and-test-infrastructure) |
| Tekton input | Tekton substitutes parameters without escaping. Pass values through environment variables or arguments; keep nontrivial logic in tested scripts | [Tekton variables](https://tekton.dev/docs/pipelines/variables/) |
| Collection dependency files | The `check-ansible` build/install smoke checks role content, not controller dependency closure. Native Builder introspection supports declared relative paths under `meta/` and rejects missing declared files; qualify it later against the installed artifact, with EE execution for compatibility | [Qualified native proof](ci-bootstrap-spec.md#collection-and-ee-artifacts) |
| Collection install smoke | `check-ansible-install` sets `ANSIBLE_COLLECTIONS_PATH`, but `ansible-doc` still scans the Python path, so an installed copy could satisfy the role count; disabling that scan is a [queued fix](ci-source.md#queue) | [Tool notes](ci-source.md#tool-notes) |
| Collection integrity | Native install checks payloads against FILES but omits its checksum against MANIFEST. Reuse native offline verification and compare the verified manifest to the independently retained tested digest; offline verification alone trusts a locally rewritten manifest | [Core 2.21.4 host controls and source](ci-bootstrap-spec.md#collection-content-integrity) |
| Collection build | `build_ignore` is a deny list with no negation (`*` plus `!roles` builds an empty tarball), so new files ship by default on that path. Prefer the builder's explicit `manifest` inclusions plus required-path assertions ([notes](ci-source.md#tool-notes)). The measured rebuilds changed tarball bytes but not `MANIFEST.json`. galaxy-importer hard-fails on missing `repository`, `requires_ansible` and role READMEs but only warns about undeclared collections | [measured behavior](ci-bootstrap-spec.md#measured-collection-build-and-import-behavior) |
| Input validation | Syntax checking and linting do not execute role validation. Reuse native argument specs and role preflight assertions, with runtime negative cases proving rejection before host change; no second schema/validator for the same rules | [qualified native proof](ci-bootstrap-spec.md#test-placement) |
| Bootc lint | `bootc container lint --fatal-warnings` fails the unmodified CentOS Stream 9 base on `var-tmpfiles`, flags `/var/run/frr` content as `nonempty-run-tmp`, and accepts a misspelled `kargs.d` argument, so it cannot replace a FIPS assertion | [lint coverage](containerfile-refactor-spec.md#required-outcomes) |
| OCP tests | The OTE binary silently drops EVPN specs unless the cluster has the EVPN gate, FRR provider, local gateway mode and an external FRR container. Require a nonzero EVPN case count | [OTE evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs) |

## Output rules

- For CI, follow [how to add a check](ci-source.md#how-to-add-a-check): maintained tools,
  native configuration, a `check-<name>` prerequisite in `rules.mk`, and the tool pin in the
  same PR. Custom code needs a requirement no maintained tool covers and an entry in the
  [budget](ci-source.md#custom-code-budget). Keep existing public-safety and link coverage
  until a replacement covers it.
- Never copy another product's names, product IDs, CPEs, secrets, service
  accounts, repository paths, feature-branch revisions or policy exclusions.
  Leave clearly marked placeholders for values the decision list has not settled.
- Keep matched credentials and private terms out of public logs and reports; private
  fixtures and detailed reports stay outside the repository. Local results do not show
  deployed Prow behavior.
- Resolve task bundles and images to digests at generation time; keep the
  human-readable version beside each digest.
- Do not use AppSRE (`app-interface`) onboarding scripts or pipelines. Follow the
  [product-channel contracts](bib-configuration-spec.md#customer-delivery-channels);
  AMI and collection destinations remain open decisions.
- Keep lab-only material (Terraform, WireGuard defaults, inventories) out of shipped
  artifacts, and keep customer data and credentials out of logs and public results.
