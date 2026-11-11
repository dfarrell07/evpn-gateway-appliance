# CI bootstrap specification

Source CI has clean current-SHA Prow results; proof that Tide blocks a failing run
is still missing. CORENET-7507 is Closed. CORENET-7667 still requires per-role
Molecule tests, VNI/ASN/transport validation and approved publication. The simulated
topology lane is wired into Prow. Next, test one real role entry point and prove a
native image build once source, inputs and runner are approved. Open inputs cover
Konflux onboarding (7–9), payload/base/access (10), AWS/lab testing (11) and collection
publisher/destination (15). These choices block their respective lanes, not source CI
or controller-only tests. Keep AWS, lab and publishing credentials out of PR pipelines.
Jira criteria and recorded owner/date/evidence decisions govern scope.

Owners below are proposed, as recorded in the [decision index](kickoff-decisions.md#decisions-at-a-glance).
Review directions remain proposals until an accountable owner, date and evidence are recorded.

| Input | Proposed owners | Consequence |
| --- | --- | --- |
| 7–9: product home, cluster and canary setup; open | PM / Engineering / ART (7); Engineering / Konflux platform / releng (8); Engineering / Konflux platform (9) | The Konflux build extension waits for these inputs. |
| 10: payload, RHEL base and package access | Networking / PM / Product Security | The 2026-10-01 FRR/exporter direction still needs ownership/approvals; remaining inputs are open. Native builds need approved inputs. |
| 11: backend, AWS identity, accounts and labs; open | QE / AWS / releng / management | AWS/lab lanes wait; credential-free emulation is already realized, with decision owner/date pending. |
| 15: collection publisher and destination; open | PM / AAP content / releng | Publication waits; source checks and role tests proceed. |

Qualify missing, failed, delayed and retried current-commit contexts whenever adding a
required lane. An absent Konflux context blocks only if Tide's effective required set
includes it ([merge protection](#tide-and-konflux-contexts)). Green CI, import or upload
alone proves neither complete qualification nor customer availability.

Build CI produces collection/appliance artifacts from recorded, pinned inputs;
integration CI exercises privileged, cloud and topology behavior. [Source CI](ci-source.md)
owns static `verify` checks. This document proposes later checks and records evidence;
listing a tool does not require installing it.

## Later CI

Later work does not block the [source-CI queue](ci-source.md#queue).

### Key CI infrastructure

Repository/runner state was rechecked on 2026-10-15; measurements retain their dates.

| Piece | State and remaining input |
| --- | --- |
| Prow | [Onboarding #86165](https://github.com/openshift/release/pull/86165) merged 2026-10-06. The runner builds PR-owned `Dockerfile.ci` ([current state](ci-source.md#where-things-stand)); failing-run merge proof remains missing. |
| Secret scanning/push protection | Settings are unchecked; an organization/repository owner must establish provider-token detection at push time ([deferred](ci-source.md#deferred)). |
| Update bot | None is configured here. Dependabot runs in `openshift` (`check-payload` update runs); Renovate/`mintmaker` serves Konflux. Qualify inline pip extraction [below](#build-root-update-extraction). |
| Actions | No owned EGA workflow exists. Request owner enablement for a selected optional hosted lane. |
| Konflux | No approved tenant/GitHub App setup is recorded (CORENET-7409); L6’s Konflux extension and L7’s Konflux gates wait. |
| AWS/OCP | No qualified EGA identity/cluster is recorded. AWS/OCP qualification waits; unprivileged Molecule and local simulation proceed. |

### Later sequence

Stable IDs describe useful follow-on work, not serial dependencies. Prefer role behavior
and native builds before destination certification and scheduled links. Include tool pins,
checks and guarded-source verification in the feature PR. Prove each new required context
as it arrives; gate proof and dependency extraction do not hold product tests back.

- **L1 — Gate proof.** Extend the existing `verify` proof with Prow/Tide as build/test
  contexts arrive. Include bot changes, delayed contexts and retries. Every expected
  current-commit context must block merge when missing or failed.
- **L5 — Role scenarios.** Start one reviewed role entry point with pinned Molecule and
  native Ansible inventory/playbooks. Choose dependencies and runner for that behavior.
  Destination approval, manifest migration, a tenant, another schema/parser, nox and
  destination checkers are not prerequisites. Use direct Ansible only for a demonstrated
  setup blocker. Extend to every shipped role; reject invalid inputs before mutation,
  test idempotence for mutating roles and put privileged/cloud behavior in its required
  lane ([test placement](#test-placement)).
- **L6 — Image builds.** First prove a native Containerfile build using reviewed source,
  approved base/package inputs and a qualified runner. Use [Podman](https://docs.podman.io/en/latest/markdown/podman-build.1.html)/Buildah,
  `bootc container lint` and native verification of authored systemd units. A clean build
  must pass; a broken COPY must fail. Keep resource-intensive/privileged builds separate
  from offline verify. The later Konflux extension needs tenant, GitHub App and
  multi-platform-controller (MPC) capacity. Reuse build tasks; add provenance, a software
  bill of materials (SBOM) and a qualified merge context. Local proof does not complete
  Gate B provenance, candidate qualification or release approval.
- **L2 — Update extraction.** Maintain [native extraction](#build-root-update-extraction)
  alongside tools. Dependabot or Renovate must find every intended package/image pin.
  Layout changes need image proof; bump PRs need independent candidate-image proof and
  current-SHA gate results. A base-only bump proves no pip coverage. Owner authorization
  is required to activate the bot.
- **L4 — Destination checks.** With destination/content class and supported matrix
  approved, run pinned native importer/sanity/docs checks on the reviewed tarball.
  Required checks must pass; record reviewed exceptions. Add nox only for demonstrated
  orchestration needs.
- **L3 — Scheduled checks.** Use the corresponding source targets and a scheduled runner
  for link liveness, pin resolution and fresh-resolution collection compatibility.
  Use lychee after coverage parity, scheduled Prow or owner-enabled Actions.
  A broken link must fail with a retained report, without blocking unrelated PRs or
  requiring unrelated lint. Automatic issue creation is separate work.
- **L7 — Integration.** The simulated CORENET-7508 lane needs reviewed roles/image and
  kernel networking. Run containerlab from the appliance image, as openperouter does,
  through runner-independent `test/e2e/run_remote.sh` → `run.sh` on Prow or a VM.
  Later disk-boot, AWS-lifecycle, OCP and release-policy gates need their respective
  artifacts/infrastructure. Require a nonzero set of EVPN checks
  ([pipeline contract](pipeline-spec.md#3-integration-gates-and-test-infrastructure)).

Add security/workflow engines only for demonstrated coverage gaps worth maintaining;
native lint and product scenarios need no speculative scanner suite or workflow platform.

### Build-root update extraction

On 2026-10-06, offline Renovate 44.119.1 found only the build-root base image and missed
inline pip pins; it extracted a requirements file read with `pip install -r`.
Dependabot also needs a supported Python manifest; this is a source read, not an EGA run
([evidence](ci-source.md#build-root-updater-extraction-evidence)).
For automation, first move `Dockerfile.ci` pins into a native manifest, verify the
[source change](ci-source.md#how-to-add-a-check) and assign one updater per pin.
Bot activation remains the repository owner’s choice and blocks no other check.

## Required source checks

The read-only 2026-10-16 criteria refresh closed CORENET-7507’s YAML/Ansible lint;
[CORENET-7667](https://redhat.atlassian.net/browse/CORENET-7667) retains per-role
Molecule, VNI/ASN/transport validation and approved Hub/Galaxy build/publication.
Merged `check-ansible` lint/build/install checks are the baseline. Nox, a second schema,
documentation style lint and a new execution environment are not acceptance criteria.

Use `make verify OFFLINE=1`, one native target/prerequisite per selected check, and
the [source queue](ci-source.md#queue). Install tools in the CI image; prove clean and
seeded-failure execution. Test tarballs outside the checkout. Static checks do not
execute argument validation or establish runtime dependencies; runtime negative cases
must invoke deployment’s argument specs/preflight and reject input before change.
Source verification needs no AWS identity, tenant or workstation; grant role-test
privileges only for demonstrated behavior.

The [prototype measurements](source-evidence.md#prototype-source-check-measurements)
explain syntax-check dependency gaps, build exclusion gaps and scanner blind spots.

### Use maintained tools; keep custom checks small

Prefer maintained, pinned tools. The [custom-code budget](ci-source.md#custom-code-budget)
owns helpers and retirement conditions; [deferred](ci-source.md#deferred) explains scanner/link
replacement limits. Reuse [peer configurations](prior-art.md#choose-the-example-by-delivery-problem)
selectively; copy neither whole hook suites nor suppressions.

#### Findings that change the design

- Prow is required. Relevant Actions runs were absent in `openshift` peers on 2026-10-01;
  enabling Actions needs owner authorization.
- Pre-commit downloads hook environments at runtime; offline verify instead uses
  `Dockerfile.ci` pins and Make.
- Require current-SHA execution; skips cannot substitute. Existing verify has no path filters.
- Check generated-output drift only where generation exists.
- ShellCheck misses shell inside Tekton Tasks. When authoring Tasks, reuse native catalog
  checks such as Checkton and upstream tests.
- Fix publication authorization, permissions, checkout persistence and pins before
  granting credentials ([contract](#collection-and-ee-artifacts);
  [superseded finding](source-evidence.md#superseded-workflow-security-finding)).

#### Custom-logic audit

Use native mechanisms first; add only the missing product assertions.

| Work | Native mechanism and residual contract |
| --- | --- |
| Collection | Use build/install/verify, approved publishing and `manifest` inclusions. Assert required content, tested identity and [readback](#collection-and-ee-artifacts). |
| Roles/topology | Reuse role preflight and reviewed health checks in the containerlab EE lane (7508); add appliance scenarios and expected-case pytest/testinfra assertions ([placement](#test-placement)). |
| Candidate/results | Use jq, maintained result formatting and effective Conforma policy; verify exact set, nonzero cases and trusted subject/revision ([candidate](pipeline-spec.md#candidate-snapshot), [results](#test-placement)). |
| AWS | Reuse backend provisioning, cleanup and durable records; use Boskos only for shared Prow labs. Cover partial creation/cancellation and owned-resource cleanup ([contract](bib-configuration-spec.md#disk-validation-and-aws-lifecycle)). |
| Evidence | Reuse release/backend/archive records; prove missing binding/retrieval and channel [readback](pipeline-spec.md#customer-readback) ([visibility](#evidence-visibility)). |
| Metrics/FIPS | Use promtool when rules exist, check-payload and built-image bootc lint; add product series/state and boot/runtime assertions ([metrics](pipeline-spec.md#metrics-corenet-74997504), [image](containerfile-refactor-spec.md#required-outcomes)). |

These selected-lane requirements do not mandate six programs. Exercise one real backend
scenario before writing an adapter. A few PipelineRuns need no task-repository scaffold.
Carriers, EEs, formatters, policy engines and ledger services each need a product or
demonstrated implementation need ([sources](prior-art.md#choose-the-example-by-delivery-problem)).

### What may block a pull request

Tie source merge checks to maintained source and pinned tools. Schedule changing
advisories, scanner databases, link liveness, latest versions and
[fresh-resolution compatibility](#collection-and-ee-artifacts); gate release only where
approved product/security policy requires it. Runtime lanes retain their requirements.
Vulnerability acceptance has a separate release gate ([Policy row](agent-guide.md#verified-facts-that-are-easy-to-get-wrong)).
Verify’s link check is offline. Schedule a later qualified native online target;
local `make check` retains authenticated helpers until replacement proofs pass.

## Test placement

Run native lint, collection build/install and scanning on PRs and pushes.
Add schemas only for demonstrated invariants. Use native Ansible inventories/playbooks
in Molecule; localhost controller/preflight cases need no container driver or cloud identity.
Run unprivileged cases in normal CI. Tests needing Podman privileges, systemd, kernel
networking, AWS, physical trunks, Direct Connect or OCP EVPN need an appropriate ITS
(IntegrationTestScenario), Testing Farm, delegated lab or VM-provisioning Prow lane
such as `ci/prow/e2e`.

Test each mutating role’s Molecule `idempotence`: 7499 requires idempotent deployment
and teardown; the AWS role hand-builds idempotency around 46 `aws` command calls
([audit](source-audit.md#aws-role-and-certified-content)). Record unsupported driver
steps and their covering lane. Document mock/container overrides and which lane proves
hidden kernel, FIPS, SELinux or AWS behavior. Invalid VNI, ASN and transport cases must
assert failure before mutation, an unchanged host and the failure report (7499, 7501, 7667).

Use `meta/argument_specs.yml` for types/required values/choices and role preflight for
bounds and cross-field rules. Exercise deployment entry points, using installed artifacts
for packaging-sensitive cases. Keep negatives in Molecule; if a setup blocker requires
direct Ansible, reuse its playbooks and remove duplicate execution once Molecule owns them.
An isolated metadata validator cannot prove deployment rejects input. On 2026-10-12,
core’s `validate_argument_spec` accepted negative VLAN/ASN and unimplemented `ipsec`
in the [on-prem specs](https://github.com/openshift/evpn-gateway-appliance/blob/31cfdbb94c680a5107d8fc5ccd246a30b25860f6/ansible/roles/evpn_onprem_appliance/meta/argument_specs.yml);
only unknown transport failed. Add assertions before the first mutating task.

Molecule’s [Ansible-native configuration](https://docs.ansible.com/projects/molecule/ansible-native/)
([source](https://github.com/ansible/molecule/blob/da31a19eb0c2aa50faa7255a42ee9792bafa4361/docs/ansible-native.md))
ran localhost converge/verify without a driver, VM or credentials in local 26.10.0 proof
on 2026-10-12. Start one real role, without example host-key bypasses or an upfront matrix.
Merged [role validation](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/playbook/role/__init__.py)
and [validation action](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/plugins/action/validate_argument_spec.py)
define the entry point. Keep fixtures with the scenario and residual glue in the
[source budget](ci-source.md#custom-code-budget).

Reuse reviewed health assertions across role/topology/boot/upgrade tests.
Merged [health role](https://github.com/openshift/evpn-gateway-appliance/blob/31cfdbb94c680a5107d8fc5ccd246a30b25860f6/ansible/roles/evpn_health_check/tasks/main.yml)
and [playbook](https://github.com/openshift/evpn-gateway-appliance/blob/31cfdbb94c680a5107d8fc5ccd246a30b25860f6/ansible/playbooks/health-check.yml)
assert conditionally on inventory groups; they remain unqualified. Prove expected
assertions ran: missing groups/skipped branches prove nothing, and single-host boot
cannot prove three-node behavior. Use tmt only when the backend benefits; do not rewrite
product checks or ship a harness merely for invocation.

CORENET-7508 needs kernel networking, without credentials. [Peer runners](prior-art.md#hosted-runners-and-multihoming)
support simulation; 7502 must assert Type-1 routes, ES readiness, MAC learning and DF
election, with physical LACP qualified separately. Containerlab emulates three autonomous
systems—the on-prem appliance, relay and workload—and a TGW transit node. It uses the
appliance image, collection `deploy.yml` in a test execution environment (EE), and its
health check. Reserve kind/real OVN-K for later OCP interoperability.
`Dockerfile.ci` pins tools; `make ee-image` builds the EE. Runner-independent
`test/e2e/run.sh` runs the lane; `run_remote.sh` exports base images, transfers them
over SSH, builds on the target and invokes it. [release#87688](https://github.com/openshift/release/pull/87688),
merged 2026-10-29, wires `ci/prow/e2e` to an EC2 VM through
`openshift-image-based-infra-aws-ec2` ([step](https://github.com/openshift/release/blob/b7c7fa63d07cea4f2221d030964fb359b5dde226/ci-operator/step-registry/openshift/evpn-gateway-appliance/e2e/openshift-evpn-gateway-appliance-e2e-commands.sh)).

[System Roles](prior-art.md#system-roles-hosted-kvm) demonstrates hosted KVM; Actions needs
repository-owner enablement (PCO-1330). Exercise actual EGA artifacts. Konflux’s
`kind-aws-spot` provides SSH VMs with run-owned Secrets and timeout/`deprovision`
cleanup ([BIB](bib-configuration-spec.md#verified-task-baseline)).
Ordinary Prow pods are unprivileged. Rootless `nested_podman` uses user namespaces and
SETUID/SETGID ([SCC](https://github.com/openshift/release/blob/f348a67312/clusters/build-clusters/build-shared/nested-podman/rbac.yaml));
it may support veth/bridge/VXLAN in its network namespace but cannot load modules.
Canary it before selecting it over hosted runners, Konflux VMs or privileged claimed-cluster pods.

CORENET-7509 needs running AAP for templates, surveys, webhooks, RBAC and approvals.
Keep configuration as code in the collection using certified `ansible.controller`/
`ansible.platform`; use validated `infra.aap_configuration` only if content class allows.
Apply it to disposable AAP: the [containerized installer](https://gitlab.cee.redhat.com/ansible/aap-containerized-installer/-/tree/6277f6bb)
single-host growth VM or the OCP operator. EE execution alone cannot test this.
AAP’s ephemeral configuration-as-code testing remains in progress
([ANSTRAT-2281](https://redhat.atlassian.net/browse/ANSTRAT-2281)).

Version dashboards/rules. Use pinned `promtool check rules --lint-fatal` and
`promtool test rules` when rules exist. Verify series, labels and query states,
including valid empty healthy results ([metrics](pipeline-spec.md#metrics-corenet-74997504)).
Add dashboard lint only for demonstrated invariants.

Use component-context tests for PR feedback and required push-context tests on complete
post-nudge candidates ([pipeline](pipeline-spec.md#3-integration-gates-and-test-infrastructure)).
Optional ITSs cannot be sole proof of qcow2/raw-to-AMI boot, upgrade/rollback or EVPN interoperability.
Prove adapter failures for failed assertions, zero cases, missing/malformed `TEST_OUTPUT`,
skips, timeout and credentials. Konflux reads TaskRun results, accepts SKIPPED/WARNING and
can pass without results. Require task/assertion coverage, truthful counters, detailed logs
and infrastructure failures that fail the gate; emit results from the test Task.

`TEST_OUTPUT` requires case-sensitive `result` and a 10-digit epoch or ISO date-time
`timestamp`. Reuse `make_result_json` ([konflux-test 93d5bd8f](https://github.com/konflux-ci/konflux-test/blob/93d5bd8fc7acab112e33cd37c07d7398d05270aa/test/utils.sh));
its [tests](https://github.com/konflux-ci/konflux-test/blob/93d5bd8fc7acab112e33cd37c07d7398d05270aa/unittests_bash/test_utils.bats)
are source evidence, not EGA proof. The [2026-10-08 probe](source-evidence.md#test-result-formatter-probe)
found empty output and invalid counters with success. Validate one emitted JSON result
and nonnegative integer counters with jq against the [controller contract](https://github.com/konflux-ci/integration-service/blob/2508848c0ee92ee1896de755ea38b586070348de/helpers/integration.go);
fail invalid output. Map failures/errors to FAILURE/ERROR; SUCCESS requires all expected,
nonzero cases and verified candidate evidence. Formatting proves neither cases nor subject.
For external backends, verify deployed image/digest and installed collection from runtime
evidence; reject unverifiable subjects. Parameters/echoed commands are insufficient.

Adapt stock `run-prowjob` for the full candidate and selected EVPN job. Its public GitHub
archive URL from PaC labels suits this repository, but it selects one triggering Component,
emits no `TEST_OUTPUT` and leaves remote jobs running on interrupt. Retain remote IDs early,
collect case results and prove bounded cleanup after Tekton cancellation/loss
([examples](prior-art.md#openshift-ci-adapters)).

## Evidence visibility

Choose evidence access independently of source-repository visibility. Use synthetic
traffic and inventories for qualification. Public results should preserve candidate
digests, run/test identities, assertion counts and useful failure diagnostics.
Keep customer/support captures and private inventories in approved restricted
storage, with the same candidate/run binding and release-gate read access.

Prevent credentials from entering stdout, JUnit, `TEST_OUTPUT.note`, console logs
or packet captures; disable shell tracing around secret handling and use Ansible
`no_log` where needed. Sanitize before publishing: integration reports copy task
notes into forge reports, and PaC can publish failure-log snippets. Check all output
surfaces with synthetic sensitive markers; a private artifact bucket does not
protect text already posted on a public PR. Automatic step-log masking remains
unproven for the target deployment ([source
evidence](source-evidence.md#3-retention-spans-artifacts-credentials-and-execution-sites)).

If a selected lane exports logs needed for qualification, verify access and completeness
and fail required evidence collection on missing or unreadable logs. Reuse the backend
records where sufficient; the stock [export task](prior-art.md#log-export-and-public-results)
can report success despite missing pods or failed reads.

## Collection and EE artifacts

Start reviewed role behavior tests before destination-required importer/sanity workflows;
the [later priorities](#later-sequence) keep these independent. Tests that exercise packaging
still use the installed tarball. Publishing to the chosen destination continues to require
its full supported checks; early role testing is not certification evidence.

Build the collection tarball from the valid collection root and retain its
archive checksum, tested `MANIFEST.json` digest, source revision and build provenance.
Verify the [native checksum chain](#collection-content-integrity), not only the manifest's presence. Validate `galaxy.yml`,
`meta/runtime.yml`, role argument specifications, version compatibility and
exclusion of lab payload, inventory, secrets and build output. Run pinned
`galaxy-importer` against the built tarball with explicit, verified configuration
for the chosen destination/content class. Its default disables `ansible-test`;
a successful local import is not certification. Add the required sanity/core-version
matrix separately, using AAP's agreed requirements rather than stale example pins;
for certified content, the Ansible partner team's SHA-pinned certification checker
bundles importer, production-profile lint and sanity-matrix jobs.
Use direct native commands for the selected importer/sanity checks; `ansible-test sanity`
installs its test environments from the network, so it runs in this lane rather than the
offline `verify` gate. Consider antsibull-nox
only when a real matrix or repeated environment setup would otherwise require custom orchestration.
The source read on 2026-10-07 of merged
[`antsibull-nox` `d611d9a8`, build/import session](https://github.com/ansible-community/antsibull-nox/blob/d611d9a87ee543eca2092a56650ce3a7b68ada0a/src/antsibull_nox/sessions/build_import_check.py)
found default Galaxy downloads and unconstrained core/importer installation. A wrapper pin
alone does not establish offline execution or reuse the CI toolchain. If selected for a
real matrix, configure only needed sessions and qualify provisioning/artifact identity;
no wrapper, docs/license suite or EE build is prerequisite to initial native smoke/lint.

### Measured collection build and import behavior

The [collection probes](source-evidence.md#collection-build-and-import-probes)
show that deny lists expose new files by default; imports miss undeclared dependencies
and private payloads; and installation can borrow roles from the Python path.
Manifest identity can survive changed archive bytes but needs content verification.
Requalify the selected consumer and counterexamples when tools change.

### Collection content integrity

Merged ansible-core 2.21.4
[`997ad6b3`, `lib/ansible/galaxy/collection/__init__.py`](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/galaxy/collection/__init__.py)
builds `MANIFEST.json` with the SHA-256 of `FILES.json`, which lists payload checksums.
`install_artifact` checks payloads against `FILES.json` but omits the manifest-to-FILES
checksum comparison. `verify_local_collection` checks that link too. Comparing only
`MANIFEST.json` or relying on install success does not establish this chain.

The [checksum-chain probe](source-evidence.md#collection-checksum-chain-probe)
confirmed that installation can accept content that offline verification rejects.

In PR CI the tarball is built and installed in one job, so this matters once an artifact moves
between systems. At publication/readback, run `collection verify` and require both
content verification and the independently retained tested manifest digest; signature
verification authenticates that root when the channel supports it. Retain the tarball
checksum for exact-byte transfers; a trusted rebuild may change gzip bytes, so compare
verified content identity. Offline verification alone trusts the local manifest.
Installed-content verification does not scan unlisted archive members or replace
the approved packaging and public-input exclusions.
Use the [native verification contract](https://docs.ansible.com/projects/ansible/latest/collections_guide/collections_verifying.html);
no project checksum walker, new artifact schema or second workspace is needed.

The merged `ansible/tools/check-collection-tarball.sh` reports unapproved root paths,
requires README/runtime metadata and prints the manifest digest, but does not classify
files inside approved directories; `check-ansible-install` separately requires every
source role to be discoverable. Keep it until native manifest inclusions plus
required-path checks replace it ([budget](ci-source.md#custom-code-budget)).

Keep CI on the canonical repository and choose the approved destination and trusted
publisher under [decision 15](kickoff-decisions.md). For hosted Hub with owner-enabled Actions,
the [examples](prior-art.md#collection-and-lifecycle-references) provide a GitHub-release path
using ansible-content-actions' `release_ah.yaml`; Actions is a prerequisite for that workflow,
not for native collection publication. If selected, use a SHA-pinned, reviewed copy or
wrapper that compares the rebuilt `MANIFEST.json` digest with the tested one
and verifies its content chain before `ansible-galaxy collection publish`; tarball
bytes legitimately differ between builds of one commit. Hold the credential in a GitHub environment that
only approved release tags and release owners can deploy. Prefer the workflow's
service-account inputs: a personal offline token lapses unless something refreshes
it, which is why the same repository carries `refresh_ah_token.yaml`. Canary that
an unapproved tag, branch or fork cannot reach the environment and that a
rejected candidate cannot publish.

For an owner-selected Actions workflow, use least-privilege `permissions`,
`persist-credentials: false` on checkout, SHA-pinned actions and job timeouts. Pass shell
values through `env` instead of `${{ }}` expansion; never check out PR code in a
`pull_request_target` job. Start with native `actionlint`; add `zizmor` only for identified
security rules not covered by actionlint. Include selected tool pins with the workflow feature.
See GitHub's [secure-use guide](https://docs.github.com/en/actions/reference/security/secure-use)
and zizmor's [audits](https://docs.zizmor.sh/audits/).

A Konflux tenant publisher (RHTAS carrier image plus the standard `ansible-galaxy` publisher) or
AAP's Zuul job are alternatives. For a tenant publisher, declare the `release`, `releasePlan` and
`snapshot` string inputs; the controller supplies `namespace/name` references, unlike ITS `SNAPSHOT`
JSON. A separate service account in the build namespace does not isolate Hub credentials from
workloads that can select it or mount its secrets, so production use needs a managed or otherwise
isolated release service ([Konflux trust model](https://konflux-ci.dev/docs/trust-model/)).
Whichever path is chosen, rehearse on an isolated trial server or repository with verified
visibility and promotion settings. Hub's `staging` approval queue is not isolated: auto-approval can
promote its contents, and hosted Hub expects uploads ready for approval (AAP-47430).
`release_ah.yaml` hard-codes the production hosted Hub URL, so rehearse through a wrapper that
targets the trial server. The disposable AAP proposed above for CORENET-7509 can be that server: the
containerized installer's `samples/inventory-growth` includes `[automationhub]`.

Serialize collection publication and record destination, FQCN, version, manifest
digest and import/approval status. Wait for successful import and any required
approval, then poll customer visibility with a bounded timeout; upload completion
alone is not enough. Assign recovery ownership for a failed importer/approval
service and rehearse a retry (AAP-93498/93724). Resume an existing version only when
its verified content matches the tested manifest digest; otherwise fail and use a new version.
Do not delete/re-upload to make a retry pass. Verify through the actual customer
endpoint before installation; version equality alone is insufficient.

Follow the selected destination's approved signing contract. Where it requires collection
signatures, verify them with the customer's trusted keyring, independently of any OCI
carrier. When that contract uses Ansible's signature protocol, require `+1` or the
approved stricter count:
plain `1`/`all` accept an empty signature set, and `1` is ansible-core's default, so an
unsigned collection installs without complaint (read in 2.21.4's `verify_file_signatures`).
For that contract, reject unsigned, wrong-key and tampered content. Installing the extracted
local tarball does not exercise server-provided signatures; signed readback must use the
exact FQCN/version from the destination.
[Consumer
verification](https://docs.ansible.com/projects/ansible/latest/collections_guide/collections_installing.html#installing-collections-with-signature-verification).

Keep supported dependency ranges in collection metadata and a resolved version /
checksum inventory for CI, including transitive collections and Python libraries.
Check the built `MANIFEST.json`, runtime metadata and customer documentation agree.
Exercise claimed minimum and current allowed resolutions in the supported AAP EE;
schedule fresh-resolution compatibility checks, recording the new resolved inventory
without silently changing a qualified candidate's inputs. AAP-93724's dependency
break and AAP-94061's packaged/README mismatch motivate these checks.
Hermeto's native Galaxy support remains unimplemented (STONEBLD-3730). Do not
mistake `requirements.yml` for a complete lockfile or carrier RPM SBOMs for the
collection's dependency inventory. Reuse RHTAS's prior-release-to-candidate
Molecule sequence with explicit versions and pinned tooling; see `prior-art.md`.

Declare controller-side Python/system dependencies in packaged files that `ansible-builder` can
discover; keep development dependencies separate. Collection `meta/execution-environment.yml`
references paths relative to the collection root. Do not mandate root `requirements.txt` or
`bindep.txt`: the [native collection metadata contract](https://docs.ansible.com/projects/builder/en/latest/collection_metadata/)
also supports declared files under `meta/`.

`check-ansible-install` already runs `ansible-builder introspect` on the installed
collection; a missing declared dependency file fails it, and declared files may live under
`meta/` ([Builder source](https://github.com/ansible/ansible-builder/blob/ea0df628f9d36b34d64b0d93f3491ecd17ef4426/src/ansible_builder/_target_scripts/introspect.py)).

Run introspection against the installed artifact and require its expected dependency inventory.
Successful discovery alone does not prove undeclared requirements or EE compatibility. Exercise
the selected roles in the supported AAP EE, including localhost filters, SDKs/CLI tools and
writable paths used there. Use an approved existing EE or a pinned test EE; a workstation install
alone cannot establish that contract.

An EVPN-owned Execution Environment is optional unless Product approves it as a
shipped artifact. If shipped, pin its base and builder images, generate its context
with a pinned `ansible-builder`, and validate the generated Containerfile with
the target cluster's current build pipeline. Do not assume a generated stage
name, a raw-tarball OCI workaround, an EC exception, or a particular catalog task
without a reviewed target-cluster precedent. A non-shipped, test-only EE already exists for
the CORENET-7508 lane (`test/e2e/ee/`, built from the collection's own EE metadata by
`make ee-image` with a pinned `ansible-builder`); it is distinct from any shipped product EE,
and this pin-and-validate guidance applies to it.

## Konflux implementation checks

Configure and test merge protection separately from release gates. Exercise a
change to each declared build input, including lockfiles/tool config, to prove CEL
path filters trigger the intended pipelines. A filter listing only source directories
misses declared inputs such as build-argument files and prefetched modules, and a
merged commit that matches no path produces no build for that revision, so a
Snapshot can lack the newest commit's component.

Apply the same test to every other change filter. Prow's `run_if_changed` and
`skip_if_only_changed` match a regular expression against each changed path ([Prow
jobs](https://docs.prow.k8s.io/docs/jobs/#triggering-jobs-based-on-changes)): the first runs a job
if any path matches, the second skips it only if all paths match. Prefer a short
`skip_if_only_changed` list of documentation-only paths, so a new top-level directory runs checks
by default, over a `run_if_changed` list that must name every input. The first source gate
remains `always_run`. Add a later lane's filter only when its runtime cost justifies it; use the
platform's native filter configuration and seeded changes to declared inputs, configuration,
a new top-level path and excluded docs to record which contexts run. That is filter evidence,
not a separate repository path-classification program.

### Tide and Konflux contexts

In the `openshift` org, Prow's tide merges. Its per-repository context options in
[`core-services/prow/02_config/_config.yaml`](https://github.com/openshift/release/blob/4069337512/core-services/prow/02_config/_config.yaml)
treat present non-Prow contexts, such as Konflux checks, as required unless the
repository sets `skip-unknown-contexts` or an optional `Red Hat Konflux.*` regex,
as some do. Tide's effective required-context set combines explicit `required-contexts`,
registered required Prow presubmits and branch-protection contexts when their import is enabled
([policy assembly](https://github.com/kubernetes-sigs/prow/blob/f21dfc59dd24d5f364a427f5d1a9d13ce4d3e598/pkg/config/tide.go),
[presubmit requirements](https://github.com/kubernetes-sigs/prow/blob/f21dfc59dd24d5f364a427f5d1a9d13ce4d3e598/pkg/config/branch_protection.go)).
A required, reporting, unconditional Prow presubmit for the target branch blocks even while its
context is absent; it needs no duplicate entry in `required-contexts`. An unregistered Konflux
context must enter that effective required set to block while absent. The upstream test case
`no policy - use prow jobs` records this automatic Prow requirement without explicit context
options ([test definition](https://github.com/kubernetes-sigs/prow/blob/f21dfc59dd24d5f364a427f5d1a9d13ce4d3e598/pkg/config/tide_test.go)).
These are inspected upstream merged code and test definitions, not a run of those tests or
proof of EVPN's deployed Tide version.

BGP Cloud Connector sets neither `skip-unknown-contexts` nor the optional regex,
and its branch protection requires two Prow contexts. An unlisted Konflux check
cannot hold a merge while absent; once reported, its pending/failing status is
required under the inspected Tide policy. On its PRs the Konflux
GitHub App for the cluster reports builds as `Konflux kflux-prd-rh02 /
<component>-on-pull-request` and ITSs as `Red Hat Konflux / <scenario> /
<application>`, with optional ITSs `neutral`. List EVPN's blocking Konflux contexts
in `required-contexts` when onboarding the repository. Review that list when ITS,
Component or Prow context names change: a missing listed context blocks merge, while
a Konflux context omitted from the effective required set does not block while absent.
Verify the current SHA's expected build/ITS set, including the interval before Konflux checks appear, after
a new commit and after a failed-then-successful retry.

The current runner builds PR-owned `Dockerfile.ci`; required contexts are
`ci/prow/images` and `ci/prow/verify`. The `main` Tide query requires `approved`,
`lgtm`, `jira/valid-reference` and `verified`, and sets no `required-contexts`,
`skip-unknown-contexts` or `trusted_apps`. Its reporting, unconditional main-branch
verify presubmit is required by native policy; qualify it with repository PR runs.
BGP Cloud Connector requires only `approved`/`lgtm`. EVPN nudge titles lack Jira keys,
so retain human reference/`/verified` handling or choose the author exception below
([onboarding record](ci-source.md#prow-onboarding-history)).

### Who may run pipelines

Include a fork/external-contributor change, its approval and a subsequent commit
in that canary. Verify both authorization to execute and required status reporting
on the current SHA. A forge label or an earlier `/ok-to-test` is insufficient.
PaC runs a PR without approval when its author is an organization member, a
collaborator, has push access to branches in the repository or is listed in the default
branch's `OWNERS`. Bot identity alone does not authorize execution; unauthorized bots
may receive no Pending status ([authorization rules](https://pipelinesascode.com/docs/guides/running-pipelines/),
[checked GitHub ACL](https://github.com/openshift-pipelines/pipelines-as-code/blob/78992f09a5fe82f0d214db8333c061b08ae6eb86/pkg/provider/github/acl.go)).
In the `openshift` org that covers thousands of people, and one `/ok-to-test`
comment is read by both Prow and PaC. Konflux PR pipelines therefore must never
receive AWS or lab credentials. SHA-qualified `/ok-to-test` is a GitHub-App-only
Technology Preview
([evidence](source-evidence.md#7-test-backends-require-adaptation-and-lifecycle-ownership)).

### Nudge PR merging

Konflux bot PRs, digest nudges included, are not org members. Prow holds their tests
for a human `/ok-to-test` unless the repository's trigger configuration lists the
cluster's app in `trusted_apps`, and tide waits for `lgtm` and `approved`. BGP Cloud
Connector configures neither: its last three nudge PRs (#116, #128, #142) waited 2–8
days for a maintainer. On the same cluster, `openshift-hyperfleet/hyperfleet-operator`
trusts `red-hat-konflux-kflux-prd-rh02` and adds a tide query that merges that
author's `konflux-nudge` PRs once required tests pass; five of its last six merged
within 25 minutes (`openshift/release` `74128203`). Every EVPN bootc change needs one
nudge PR before a complete candidate exists. Choose that configuration or owned
human review with a response target, and enable automatic merging only after the
merge-policy checks above are proven.

### Credential boundary

Before providing AWS/lab identity, approve the executed source and pipeline
revisions and enforce that approval outside contributor-controlled code. Canary
that an unapproved change cannot mount a protected Secret or select a credentialed
service account. Kubernetes workload-creation permission can grant both; an IAM
role bound to a service account alone does not approve the Git revision. Use a
separate runner/namespace or proven admission controls where that boundary is
needed. [Kubernetes permission
model](https://kubernetes.io/docs/concepts/security/rbac-good-practices/#workload-creation).

A [protected-harness precedent](prior-art.md#protecting-credentialed-harnesses)
protects tooling that drives privileged calls. It does not approve credentialed
execution of the code under test; that code still needs the approval above.

### Parallel release lines

For parallel release lines in the Application model, use separate Component sets
and Applications. Before adopting shared Components with versions/groups, prove
version-aware nudges between two maintained lines; STONEINTG-1835 tracks the gap.
Align source branches, PaC CEL/labels, nudge targets,
image/pull-secret references, approved test revisions, RP/RPA mappings and customer
update channels. Registry repositories may be shared; resource identity and
publication authority must remain explicit. Check the prepared source's product
version against the intended release line; matching version strings within the
source do not establish that mapping (AIPCC-31752). If configuration is generated,
change its authoritative inputs and review the regenerated diff, including task
revisions and upgrade-test baselines. Rehearse build → nudge → complete candidate →
stage publication, checking for unintended cross-line updates. Reuse Portal's
branch definitions and [version
overlays](https://konflux-ci.dev/docs/building/configuration-as-code/#defining-multiple-versions-or-variants-of-an-application),
or a [ProjectDevelopmentStreamTemplate](https://konflux-ci.dev/docs/patterns/managing-multiple-versions/)
as OpenPERouter's KRD tenant (`telco-5g-tenant/openperouter-operator`) does.

Validate RP/RPA application membership and the intended policy/destination in
configuration CI and release preflight. Canary a label selecting the wrong RPA
within the same origin namespace: current forward resolution bypasses the RPA's
application allowlist (RELEASE-2372), even though it rejects a different origin.

Set an accountable ReleasePlan author when using standing attribution. KRD's
local generation helper can fill a missing author, but its CI only checks presence;
review the source/generated result. Attribution is distinct from candidate approval.

### Build-to-Snapshot handoff

Canary the build-to-Snapshot handoff with concurrent builds, delayed signing and
Snapshot quota/admission failure. Observe it after the producing build finishes;
Chains/Snapshot creation depends on build completion. Record the build's
namespace/name/UID, source revision and output digest; follow its `appstudio.openshift.io/snapshot`
or `snapshots` annotation in the checked model and verify the referenced content.
Use that same run for completion and signature checks; re-listing the Component's
runs can silently validate an older successful build. Konflux's load-test probe failed
on equal timestamps and a deleted pre-start run until it selected by commit SHA
(KONFLUX-16041); cover those cases if the selected handoff uses similar lookup logic.
Monitor `test.appstudio.openshift.io/create-snapshot-status` before runs are pruned.
A successful Tekton build or timestamp-based lookup is insufficient. After a
missing-Snapshot failure, restore capacity and explicitly reconstruct a candidate
from retained verified outputs or rebuild; do not assume pruning permits automatic
recovery. Run the same required qualification on the recovered candidate.
[Controller
handoff](https://github.com/konflux-ci/integration-service/blob/11cc455b/internal/controller/buildpipeline/buildpipeline_adapter.go).

### Generated PipelineRuns and resolvers

Tekton performs [substitution without escaping](https://tekton.dev/docs/pipelines/variables/).
In custom adapters, pass external values through environment variables or arguments, quote
their use, validate constrained inputs and avoid `eval` or inserting them into script source.
The release catalog is moving its own managed-task logic from inline `script` blocks into
versioned, unit-tested scripts (RELEASE-2455). Adapter tests can feed quotes, newlines and
shell metacharacters.

A Component's `.tekton/` PipelineRuns start as generated files. Setting
`build.appstudio.openshift.io/request: configure-pac` on the Component, as the Portal
examples do, makes Konflux open a pull request that adds default
`<component>-pull-request.yaml` and `<component>-push.yaml` PipelineRuns;
`configure-pac-no-mr` skips that pull request and the team writes the files by hand
([creating a component](https://konflux-ci.dev/docs/building/creating-github/)). Treat the
generated pull request as the starting point for this plan's customizations (hermetic,
privileged-nested bootc builds, RPM prefetch, path filters, nudge files and the BIB wiring
for disk Components). Its PipelineRuns run only for submitters allowed to run them or after
an authorized `/ok-to-test` (see [who may run pipelines](#who-may-run-pipelines)).

Before changing generated PipelineRuns, inspect the selected cluster's generated
PR and push files and the exact task bundle. Check proposed fields against both
KRD's schema and the deployed CRD; support in one does not establish acceptance
by the other (KONFLUX-15811, RELEASE-2827). If an EE needs a `run-script-oci-ta`
style generation step, prove the trusted-artifact handoff, prefetch handoff, and
base-image attribution in a throwaway component first. Pin resolved bundles by
the current approved mechanism; the `build-definitions` external-task YAML files
are bundle-reference stubs, not Tekton Task definitions.

Verify updater discovery for each reference form: BIB wrappers, Git-resolved
tests, nested bundles and images invoked inside scripts. MintMaker's default
Tekton scope is `.tekton/`; qualify native managers and supported file patterns first.
A [custom manager](https://docs.renovatebot.com/modules/manager/regex/) is only for a
reproduced extraction gap worth its maintenance, with budgeted configuration and seeded
proof. Approved manual update ownership is an alternative, not a failure to implement a
new regex/parser. Keep one updater per pin. MintMaker's enabled `ansible-galaxy` and
`github-actions` managers can also
propose collection-dependency and SHA-pinned workflow updates, including
`release_ah.yaml`. Show an update proposal and rebuild path for these inputs, or assign
manual update ownership and cadence. Include generated locks: where CI installs from a lock
compiled from a human-edited input (for example `pip-compile` output), show that the update
proposal regenerates the lock, because a bot change to the input alone leaves CI on the old
locked versions and the proposal inert. RHAI's AIPCC-31900/30134 show how configured automation
can still miss references. [Manager scope](https://konflux-ci.dev/docs/mintmaker/default-config/),
[supported references](https://docs.renovatebot.com/modules/manager/tekton/).
For a selected updater, verify that intended changes produce an update PR and rebuild.
Investigate repeat-update or branch-lifecycle behavior when the chosen setup needs it;
monitor actual runs, not just webhook delivery (KFLUXSPRT-7906/9022).

Canary test-code resolution with a harmless PR-only Pipeline/Task marker and
verify the resolved SHA, including nested references. Resolver behavior depends on deployed controller version; pinned revisions receive
no PR rewrite ([dated behavior](source-evidence.md#pr-test-resolver-history)).

Keep cloud
credentials out of unapproved PR execution. Release qualification uses approved
immutable test revisions. [Tekton contract](https://tekton.dev/docs/pipelines/git-resolver/),
[controller
implementation](https://github.com/konflux-ci/integration-service/blob/11cc455b/tekton/integration_pipeline.go).

Exercise release-preflight evidence retrieval after live test PipelineRuns are
pruned, using the release identity and the target cluster's KubeArchive or export path.
Retain run UIDs, candidate digests and resolved test revisions. When retries are supported,
reconcile the accepted attempt with Snapshot status and retain attempt identities and
required evidence; prove cancellation cannot clean up another active run.
A visible historical UI entry does not prove that a release gate can read it.
Match retrieved Snapshot identity and component digests to the release record.
With their owners, prove retention/retrieval of the selected publishers' required
evidence and diagnostics; reuse retained Release/backend records where sufficient.
For a selected report-export path, canary missing reports and failed copies; a green archive job can hide both
([report-copy example](prior-art.md#security-inventory-handoff)). Common-cluster
internal-service archival is still tracked by KONFLUX-15431; tenant archival does
not establish coverage there.
For tenant release preflight and final readback, translate rejected evidence into
a failed Task/PipelineRun, not only `TEST_OUTPUT`. Prove a failed preflight prevents
publication and a failed readback fails the Release while retaining the ledger.
Before delegating EVPN's evidence gate to Conforma, canary the deployed policy/data:
required test identities, effective dates, task trust, absent/wrong-subject evidence,
retry selection and index/child coverage. Preserve complete-candidate and approved
test-revision binding; a successful scanner-attestation PoC alone is insufficient.

## Source CI completion

Make-status repair, YAML, Markdown and the collection checks merged with clean current-SHA Prow
results. A failing run that Tide refuses to merge is still unrecorded
([current state](ci-source.md#where-things-stand)).

[Source CI](ci-source.md#queue) owns the next linters. Scanner/link migrations remain deferred. [Required source checks](#required-source-checks) and
[later lanes](#later-sequence) retain the role, publication and release obligations; current
source CI does not complete those Jira criteria.
