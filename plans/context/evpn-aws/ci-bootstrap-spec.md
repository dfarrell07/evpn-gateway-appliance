# CI bootstrap specification

Source CI has clean Prow results for the current commit SHA; proof that Tide blocks
a failing run is still missing. CORENET-7507 is Closed. CORENET-7667 still requires per-role
Molecule tests, validation of virtual network identifiers (VNIs), autonomous system
numbers (ASNs) and transport inputs, and approved publication. The simulated
topology lane is wired into Prow. Next, test one real role entry point and prove a
native image build once source, inputs and runner are approved. Open decisions cover
Konflux product home, cluster and canary setup for the first trial build (7–9), payload, RHEL base and package
access (10), AWS and lab test infrastructure (11), and collection publisher and
destination (15). These choices block their respective lanes, not source CI
or controller-only tests. Keep AWS, lab and publishing credentials out of PR pipelines.
Jira criteria and decisions recorded with an owner, date and evidence govern scope.

## Source CI completion

Make-status repair, YAML, Markdown and the collection checks merged with clean current-SHA Prow
results. A failing run that Tide refuses to merge is still unrecorded
([current state](ci-source.md#where-things-stand)).

[Source CI](ci-source.md#queue) owns the next linters. Scanner and link-checker migrations remain deferred. [Required source checks](#required-source-checks) and
[later lanes](#later-sequence) retain the role, publication and release obligations; current
source CI does not complete those Jira criteria.

## Owner inputs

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

Build CI produces collection and appliance artifacts from recorded, pinned inputs;
integration CI exercises privileged, cloud and topology behavior. [Source CI](ci-source.md)
owns static `verify` checks. This document proposes later checks and records evidence;
listing a tool does not require installing it.

## Later CI

Later work does not block the [source-CI queue](ci-source.md#queue).

### Key CI infrastructure

Repository and runner state was rechecked on 2026-10-15; measurements retain their dates.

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
checks and verification of approved source in the feature PR. Prove each new required context
as it arrives; gate proof and dependency extraction do not hold product tests back.

- **L1 — Gate proof.** Extend the existing `verify` proof with Prow and Tide as build and test
  contexts arrive. Include bot changes, delayed contexts and retries. Every expected
  current-commit context must block merge when missing or failed.
- **L5 — Role scenarios.** Test one reviewed role entry point with pinned Molecule and
  native Ansible inventory and playbooks. Choose dependencies and runner for that behavior.
  Destination approval, manifest migration, a tenant, another schema or parser, nox and
  destination checkers are not prerequisites. Use direct Ansible only for a demonstrated
  setup blocker. Extend to every shipped role; reject invalid inputs before mutation,
  test idempotence for mutating roles and put privileged and cloud behavior in the required
  lanes ([test placement](#test-placement)).
- **L6 — Image builds.** First prove a native Containerfile build using reviewed source,
  approved base and package inputs and a qualified runner. Use [Podman](https://docs.podman.io/en/latest/markdown/podman-build.1.html) or Buildah,
  `bootc container lint` and native verification of authored systemd units. A clean build
  must pass; a broken `COPY` must fail. Keep resource-intensive or privileged builds separate
  from offline verify. The later Konflux extension needs tenant, GitHub App and
  multi-platform-controller (MPC) capacity. Reuse build tasks; add provenance, a software
  bill of materials (SBOM) and a qualified merge context. Local proof does not complete
  Gate B provenance, candidate qualification or release approval.
- **L2 — Update extraction.** Maintain [native extraction](#build-root-update-extraction)
  alongside tools. Dependabot or Renovate must find every intended package and image pin.
  Layout changes need image proof; bump PRs need independent candidate-image proof and
  current-SHA gate results. A base-only bump does not prove pip coverage. Owner authorization
  is required to activate the bot.
- **L4 — Destination checks.** With the destination, content class and supported matrix
  approved, run pinned native importer, sanity and documentation checks on the reviewed tarball.
  Required checks must pass; record reviewed exceptions. Add nox only for demonstrated
  orchestration needs.
- **L3 — Scheduled checks.** Use the corresponding source targets and a scheduled runner
  for link liveness, pin resolution and fresh-resolution collection compatibility.
  Use lychee after proving coverage parity; run it in scheduled Prow or owner-enabled Actions.
  A broken link must fail with a retained report, without blocking unrelated PRs or
  requiring unrelated lint. Automatic issue creation is separate work.
- **L7 — Integration.** The simulated CORENET-7508 lane needs reviewed roles and image, plus
  kernel networking. Run containerlab from the appliance image, as openperouter does,
  through runner-independent `test/e2e/run_remote.sh` → `run.sh` on Prow or a VM.
  Later disk-boot, AWS-lifecycle, OCP and release-policy gates need their respective
  artifacts and infrastructure. Require a nonzero set of EVPN checks
  ([pipeline contract](pipeline-spec.md#3-integration-gates-and-test-infrastructure)).

Add security and workflow engines only for demonstrated coverage gaps worth maintaining;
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

The read-only 2026-10-16 criteria refresh closed CORENET-7507’s YAML and Ansible lint;
[CORENET-7667](https://redhat.atlassian.net/browse/CORENET-7667) retains per-role
Molecule tests, validation of VNI, ASN and transport inputs, and approved builds and
publication to Hub or Galaxy. Merged `check-ansible` lint, build and install checks are the baseline. Nox, a second schema,
documentation style lint and a new execution environment are not acceptance criteria.

Use `make verify OFFLINE=1`, one native target or prerequisite per selected check, and
the [source queue](ci-source.md#queue). Install tools in the CI image; prove clean and
seeded-failure execution. Test tarballs outside the checkout. Static checks do not
execute argument validation or establish runtime dependencies; runtime negative cases
must invoke deployment’s argument specifications and preflight checks and reject input before change.
Source verification needs no AWS identity, tenant or workstation; grant role-test
privileges only for demonstrated behavior.

The [prototype measurements](source-evidence.md#prototype-source-check-measurements)
explain syntax-check dependency gaps, build exclusion gaps and scanner blind spots.

### Use maintained tools; keep custom checks small

Prefer maintained, pinned tools. The [custom-code budget](ci-source.md#custom-code-budget)
owns helpers and retirement conditions; [deferred](ci-source.md#deferred) explains limits on replacing scanners and link checkers. Reuse [peer configurations](prior-art.md#choose-the-example-by-delivery-problem)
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
| Roles/topology | Reuse role preflight and reviewed health checks in the containerlab EE lane (CORENET-7508); add appliance scenarios and expected-case pytest/testinfra assertions ([placement](#test-placement)). |
| Candidate/results | Use jq, maintained result formatting and effective Conforma policy; verify exact set, nonzero cases and trusted subject/revision ([candidate](pipeline-spec.md#candidate-snapshot), [results](#test-placement)). |
| AWS | Reuse backend provisioning, cleanup and durable records; use Boskos only for shared Prow labs. Cover partial creation/cancellation and owned-resource cleanup ([contract](bib-configuration-spec.md#disk-validation-and-aws-lifecycle)). |
| Evidence | Reuse release/backend/archive records; prove missing binding/retrieval and channel [readback](pipeline-spec.md#customer-readback) ([visibility](#evidence-visibility)). |
| Metrics/FIPS | Use promtool when rules exist, check-payload and built-image bootc lint; add product series/state and boot/runtime assertions ([metrics](pipeline-spec.md#metrics-corenet-74997504), [image](containerfile-refactor-spec.md#required-outcomes)). |

These selected-lane requirements do not mandate six programs. Exercise one real backend
scenario before writing an adapter. A few PipelineRuns need no task-repository scaffold.
Add carriers, EEs, formatters, policy engines and ledger services only for a product
requirement or demonstrated implementation need ([sources](prior-art.md#choose-the-example-by-delivery-problem)).

### What may block a pull request

Tie source merge checks to maintained source and pinned tools. Schedule changing
advisories, scanner databases, link liveness, latest versions and
[fresh-resolution compatibility](#collection-and-ee-artifacts); gate release only where
approved product or security policy requires it. Runtime lanes retain their requirements.
Vulnerability acceptance has a separate release gate ([Policy row](agent-guide.md#verified-facts-that-are-easy-to-get-wrong)).
Verify’s link check is offline. Schedule a later qualified native online target;
local `make check` retains authenticated helpers until replacement proofs pass.

## Test placement

Run native lint, collection builds, installs and scanning on PRs and pushes.
Add schemas only for demonstrated invariants. Use native Ansible inventories and playbooks
in Molecule; localhost controller and preflight cases need no container driver or cloud identity.
Run unprivileged cases in normal CI. Tests needing Podman privileges, systemd, kernel
networking, AWS, physical trunks, Direct Connect or OCP EVPN need an appropriate ITS
(IntegrationTestScenario), Testing Farm, delegated lab or VM-provisioning Prow lane
such as `ci/prow/e2e`.

Test each mutating role’s Molecule `idempotence`: CORENET-7499 requires idempotent deployment
and teardown; the AWS role hand-builds idempotency around 46 `aws` command calls
([audit](source-audit.md#aws-role-and-certified-content)). Record unsupported driver
steps and their covering lane. Document mock and container overrides and which lane proves
hidden kernel, FIPS, SELinux or AWS behavior. Invalid VNI, ASN and transport cases must
assert failure before mutation, an unchanged host and a failure report (CORENET-7499, CORENET-7501, CORENET-7667).

Use `meta/argument_specs.yml` for types, required values and choices and role preflight for
bounds and cross-field rules. Exercise deployment entry points, using installed artifacts
for packaging-sensitive cases. Keep negatives in Molecule; if a setup blocker requires
direct Ansible, reuse its playbooks and remove duplicate execution once Molecule owns them.
An isolated metadata validator cannot prove deployment rejects input. On 2026-10-12,
core’s `validate_argument_spec` accepted negative VLAN and ASN values and unimplemented `ipsec`
in the [on-prem specs](https://github.com/openshift/evpn-gateway-appliance/blob/31cfdbb94c680a5107d8fc5ccd246a30b25860f6/ansible/roles/evpn_onprem_appliance/meta/argument_specs.yml);
only an unknown transport failed. Add assertions before the first mutating task.

Molecule’s [Ansible-native configuration](https://docs.ansible.com/projects/molecule/ansible-native/)
([source](https://github.com/ansible/molecule/blob/da31a19eb0c2aa50faa7255a42ee9792bafa4361/docs/ansible-native.md))
ran localhost converge and verify without a driver, VM or credentials in a local 26.10.0 trial
on 2026-10-12. Start with one real role, without example host-key bypasses or an upfront matrix.
Merged [role validation](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/playbook/role/__init__.py)
and [validation action](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/plugins/action/validate_argument_spec.py)
define the entry point. Keep fixtures with the scenario and residual glue in the
[source budget](ci-source.md#custom-code-budget).

Reuse reviewed health assertions across role, topology, boot and upgrade tests.
Merged [health role](https://github.com/openshift/evpn-gateway-appliance/blob/31cfdbb94c680a5107d8fc5ccd246a30b25860f6/ansible/roles/evpn_health_check/tasks/main.yml)
and [playbook](https://github.com/openshift/evpn-gateway-appliance/blob/31cfdbb94c680a5107d8fc5ccd246a30b25860f6/ansible/playbooks/health-check.yml)
assert conditionally on inventory groups; they remain unqualified. Prove expected
assertions ran: missing groups and skipped branches prove nothing, and single-host boot
cannot prove three-node behavior. Use tmt only when the backend benefits; do not rewrite
product checks or ship a harness merely for invocation.

CORENET-7508 needs kernel networking, without credentials. [Peer runners](prior-art.md#hosted-runners-and-multihoming)
support simulation; CORENET-7502 must assert Type-1 routes, ES readiness, MAC learning and DF
election, with physical LACP qualified separately. Containerlab emulates three autonomous
systems (the on-prem appliance, relay and workload) and a TGW transit node. It uses the
appliance image, collection `deploy.yml` in a test execution environment (EE), and its
health check. Reserve kind or real OVN-K for later OCP interoperability.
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
SETUID and SETGID ([SCC](https://github.com/openshift/release/blob/f348a67312/clusters/build-clusters/build-shared/nested-podman/rbac.yaml));
it may support veth, bridges and VXLAN in its network namespace but cannot load modules.
Canary it before selecting it over hosted runners, Konflux VMs or privileged claimed-cluster pods.

CORENET-7509 needs running AAP for templates, surveys, webhooks, RBAC and approvals.
Keep configuration as code in the collection using certified `ansible.controller` and
`ansible.platform`; use validated `infra.aap_configuration` only if content class allows.
Apply it to disposable AAP: the [containerized installer](https://gitlab.cee.redhat.com/ansible/aap-containerized-installer/-/tree/6277f6bb)
single-host growth VM or the OCP operator. EE execution alone cannot test this.
AAP’s ephemeral configuration-as-code testing remains in progress
([ANSTRAT-2281](https://redhat.atlassian.net/browse/ANSTRAT-2281)).

Version dashboards and rules. Use pinned `promtool check rules --lint-fatal` and
`promtool test rules` when rules exist. Verify series, labels and query states,
including valid empty healthy results ([metrics](pipeline-spec.md#metrics-corenet-74997504)).
Add dashboard lint only for demonstrated invariants.

Use component-context tests for PR feedback and required push-context tests on complete
post-nudge candidates ([pipeline](pipeline-spec.md#3-integration-gates-and-test-infrastructure)).
Optional ITSs cannot be sole proof of qcow2 boot, raw-to-AMI boot, upgrades, rollback or EVPN interoperability.
Prove adapter failures for failed assertions, zero cases, missing or malformed `TEST_OUTPUT`,
skips, timeout and credentials. Konflux reads TaskRun results, accepts SKIPPED and WARNING and
can pass without results. Require coverage of tasks and assertions, truthful counters, detailed logs
and infrastructure failures that fail the gate; emit results from the test Task.

`TEST_OUTPUT` requires case-sensitive `result` and a 10-digit epoch or ISO date-time
`timestamp`. Reuse `make_result_json` ([konflux-test 93d5bd8f](https://github.com/konflux-ci/konflux-test/blob/93d5bd8fc7acab112e33cd37c07d7398d05270aa/test/utils.sh));
its [tests](https://github.com/konflux-ci/konflux-test/blob/93d5bd8fc7acab112e33cd37c07d7398d05270aa/unittests_bash/test_utils.bats)
are source evidence, not EGA proof. The [2026-10-08 probe](source-evidence.md#test-result-formatter-probe)
found empty output and invalid counters with success. Validate one emitted JSON result
and nonnegative integer counters with jq against the [controller contract](https://github.com/konflux-ci/integration-service/blob/2508848c0ee92ee1896de755ea38b586070348de/helpers/integration.go);
fail invalid output. Map failures and errors to FAILURE and ERROR; SUCCESS requires all expected,
nonzero cases and verified candidate evidence. Formatting proves neither case execution nor the tested subject’s identity.
For external backends, verify the deployed image and digest and installed collection from runtime
evidence; reject unverifiable subjects. Parameters and echoed commands are insufficient.

Adapt stock `run-prowjob` for the full candidate and selected EVPN job. Its public GitHub
archive URL from PaC labels suits this repository, but it selects one triggering Component,
emits no `TEST_OUTPUT` and leaves remote jobs running on interrupt. Retain remote IDs early,
collect case results and prove bounded cleanup after Tekton cancellation or loss
([examples](prior-art.md#openshift-ci-adapters)).

## Evidence visibility

Choose evidence access independently of source-repository visibility. Use synthetic
traffic and inventories for qualification. Public results should preserve candidate
digests, run and test identities, assertion counts and useful failure diagnostics.
Keep customer and support captures and private inventories in approved restricted
storage. Bind them to the same candidate and run, and preserve release-gate read access.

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

Exercise release-preflight retrieval after live test runs are pruned, using release identity
and the cluster’s KubeArchive or export path. Retain run UIDs, digests, test revisions and retry
identities; match the accepted attempt to Snapshot status and retrieved identity and digests to
the release record. Prove cancellation cannot clean another active run. Historical UI
visibility does not prove access at the release gate.
With publisher owners, prove retention and retrieval of required evidence and diagnostics;
reuse sufficient Release or backend records. Test missing reports and failed copies ([example](prior-art.md#security-inventory-handoff)).
Tenant archives do not establish coverage of internal services (KONFLUX-15431).
Rejected preflight or readback must fail Tasks and PipelineRuns, beyond TEST_OUTPUT:
preflight must prevent publication; readback must fail the Release and retain the ledger.
Before Conforma enforces the gate, test required identities, effective dates, trusted tasks,
rejection of absent or wrong subjects, retries and coverage of indexes and children. Bind evidence to the complete
candidate and approved test revision; scanner-attestation success proves none of these checks.

## Collection and EE artifacts

Test reviewed role behavior before destination certification ([sequence](#later-sequence));
packaging-sensitive tests use the installed tarball. Publication still requires the
destination’s full checks. Build from the valid collection root and retain archive checksum,
tested `MANIFEST.json` digest, source revision and provenance. Verify the
[checksum chain](#collection-content-integrity), metadata, argument specs, compatibility,
and exclusion of lab payload, inventory, secrets and output.

Run pinned `galaxy-importer` on that tarball with verified destination and content-class
configuration. Its default disables `ansible-test`; import success is not certification.
Add the agreed AAP sanity and core-version matrix, avoiding stale example pins. For certified
content, the partner team’s SHA-pinned checker bundles importer, production lint and sanity.
Use native commands; sanity downloads environments and belongs outside offline verify.
Use antsibull-nox only for demonstrated matrix or setup needs. Its merged
[build/import session d611d9a8](https://github.com/ansible-community/antsibull-nox/blob/d611d9a87ee543eca2092a56650ce3a7b68ada0a/src/antsibull_nox/sessions/build_import_check.py)
was read on 2026-10-07; it downloads Galaxy content and unconstrained core and importer by default.
Pinning a wrapper does not prove offline execution or toolchain reuse. If selected, configure needed sessions
and qualify provisioning and artifact identity. Wrappers, documentation and license suites,
and EE builds are not prerequisites for initial smoke tests or lint.

**Publisher choice, publication and readback.**

Keep CI canonical; choose the destination and trusted publisher under decision [15](kickoff-decisions.md).
Owner-enabled hosted-Hub Actions may use [release_ah.yaml](prior-art.md#collection-and-lifecycle-references);
Actions is required for that workflow, not native publication. Review and SHA-pin its
copy or wrapper; compare rebuilt and tested manifest digests and verify content before `ansible-galaxy collection publish`.
Restrict credentials to an environment for approved release tags and owners. Prefer service-account
inputs; personal offline tokens expire without refresh (`refresh_ah_token.yaml`).
Prove branches, forks and unapproved tags cannot access it, and rejected candidates cannot publish.

Use least-privilege permissions, checkout `persist-credentials: false`, SHA-pinned actions
and timeouts. Pass shell values through `env`, avoiding interpolation; never check out PR
code in `pull_request_target`. Pin native actionlint; add zizmor only for identified
security gaps ([GitHub](https://docs.github.com/en/actions/reference/security/secure-use),
[zizmor](https://docs.zizmor.sh/audits/)).

Alternatives are a Konflux tenant publisher using RHTAS’s carrier and standard
`ansible-galaxy` publisher, or AAP Zuul. Tenant publishers declare string inputs
`release`, `releasePlan`, `snapshot`; the controller passes `namespace/name` references,
unlike ITS SNAPSHOT JSON. Build-namespace service accounts do not isolate Hub secrets
from workloads that can select or mount them. Production needs managed or otherwise isolated
release execution ([trust model](https://konflux-ci.dev/docs/trust-model/)).

Rehearse on an isolated trial server or repository with verified visibility and promotion.
Hub staging can auto-approve, and hosted Hub expects approval-ready uploads (AAP-47430).
Wrap `release_ah.yaml`’s hard-coded production URL for trials. Disposable CORENET-7509 AAP can host
this: installer `samples/inventory-growth` includes `[automationhub]`.
Serialize publication; record destination, fully qualified collection name (FQCN), version, manifest digest, import status and approval
status. Await import and approval; verify customer visibility within a bounded time. Assign failed-service recovery
ownership and rehearse retries (AAP-93498 and AAP-93724). Resume a version only for verified tested
content; otherwise use a new version. Never delete and re-upload to force success. Verify visibility through the
actual endpoint customers use before installing; version equality is insufficient.

**Dependencies and execution environments.**

Keep supported dependency ranges plus resolved versions and checksums, including transitive
collections and Python dependencies. Align built MANIFEST, runtime metadata and docs. Exercise minimum and current
allowed resolutions in supported AAP EEs; schedule fresh resolutions with a new inventory,
preserving qualified inputs. AAP-93724 and AAP-94061 show dependency, documentation and package failures.
Hermeto Galaxy support is unimplemented (STONEBLD-3730); requirements.yml is not a lockfile,
and carrier RPM SBOMs do not inventory the collection. Reuse RHTAS’s explicitly versioned,
pinned prior-release-to-candidate Molecule sequence ([prior art](prior-art.md)).

Package controller Python and system dependencies so Builder can discover them, separate from development
dependencies. `meta/execution-environment.yml` paths are collection-relative; declared
files may live under `meta/`, without mandated root requirements or bindep files
([metadata](https://docs.ansible.com/projects/builder/en/latest/collection_metadata/)).
The install smoke test already introspects; missing declared files fail
([Builder source](https://github.com/ansible/ansible-builder/blob/ea0df628f9d36b34d64b0d93f3491ecd17ef4426/src/ansible_builder/_target_scripts/introspect.py)).
Require the expected installed-artifact dependency inventory, then exercise roles in supported
AAP EEs, including localhost filters, SDKs, CLI tools and writable paths. Successful introspection does not prove that undeclared requirements are installed or that
roles work in the supported EE. A workstation installation cannot establish that compatibility. Use an approved existing or pinned test EE.

An EVPN-owned shipped EE needs Product approval. If shipped, pin the base and builder, generate with
pinned Builder and validate its Containerfile against the target cluster’s pipeline.
Do not assume stage names, raw-tarball OCI workarounds, Enterprise Contract (EC) exceptions or catalog tasks
without reviewed cluster precedent. The non-shipped CORENET-7508 test EE (`test/e2e/ee/`,
`make ee-image`) uses collection EE metadata and pinned Builder; qualify it likewise.

### Measured collection build and import behavior

The [probes](source-evidence.md#collection-build-and-import-probes) show deny-list exposure
to new files, importer blind spots for undeclared dependencies and private payloads, and role
discovery through Python paths. Manifest identity can survive changed archive bytes;
installation still needs isolation and dependencies must be declared. Requalify consumers
and counterexamples when tools change.

### Collection content integrity

Merged core 2.21.4 [997ad6b3](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/galaxy/collection/__init__.py)
puts `FILES.json`’s SHA-256 in `MANIFEST.json`; FILES lists payload checksums.
`install_artifact` checks payloads but omits manifest-to-FILES comparison;
`verify_local_collection` checks both ([host probe](source-evidence.md#collection-checksum-chain-probe)).
PR CI builds and installs in one job. Across systems, run collection verify and compare the
manifest with the independently retained tested digest. Offline verification trusts the
local manifest; supported signatures authenticate that root. Keep archive checksums for
exact-byte transfers; trusted rebuilds may change gzip bytes, so compare verified content.
Verification misses unlisted archive members and cannot replace packaging and public-input
exclusions. Use [native verification](https://docs.ansible.com/projects/ansible/latest/collections_guide/collections_verifying.html),
without a project checksum walker, new schema or second workspace.

`check-collection-tarball.sh` reports unapproved root paths, requires a README and runtime
metadata and prints the manifest digest; it cannot classify files inside approved
directories. Install smoke requires every source role. Retain these checks until native
manifest inclusions and required-path assertions replace them ([budget](ci-source.md#custom-code-budget)).

Follow destination signing rules and the customer’s trusted keyring, independently of any
Open Container Initiative (OCI) carrier. Ansible’s signature protocol requires `+1` or the approved stricter count:
plain `1` and `all` accept empty sets; core 2.21.4 defaults to `1` in
`verify_file_signatures`. Reject unsigned, wrong-key and tampered content. Read back the
exact FQCN and version from the server; extracted local tarballs do not exercise server signatures
([consumer verification](https://docs.ansible.com/projects/ansible/latest/collections_guide/collections_installing.html#installing-collections-with-signature-verification)).

## Konflux implementation checks

Test merge protection separately from release gates. Seed changes to every declared build
input, including lockfiles, tool configuration, build arguments and prefetched modules.
Prove Common Expression Language (CEL) path filters trigger builds: an unmatched merged commit can leave the Snapshot
without that revision. Apply this proof to other filters.
Prow `run_if_changed` matches any changed path; `skip_if_only_changed` skips only when
all match ([semantics](https://docs.prow.k8s.io/docs/jobs/#triggering-jobs-based-on-changes)).
Prefer a short docs-only skip list so new directories run by default. Keep the first
source gate `always_run`; add later filters only for justified runtime costs. Use native
filters and seeded changes to inputs, configuration, new paths and excluded documentation; no classification program is needed.

### Tide and Konflux contexts

Prow’s Tide merges `openshift` PRs. Inspected
[repository options](https://github.com/openshift/release/blob/4069337512/core-services/prow/02_config/_config.yaml)
require present non-Prow contexts unless skipped or matched by optional `Red Hat Konflux.*`.
Tide combines explicit required-contexts, registered required Prow presubmits and branch-protection contexts when their import is enabled ([assembly](https://github.com/kubernetes-sigs/prow/blob/f21dfc59dd24d5f364a427f5d1a9d13ce4d3e598/pkg/config/tide.go),
[requirements](https://github.com/kubernetes-sigs/prow/blob/f21dfc59dd24d5f364a427f5d1a9d13ce4d3e598/pkg/config/branch_protection.go)).
A reporting, unconditional required Prow presubmit blocks even before reporting;
it needs no duplicate explicit entry. Unregistered Konflux contexts block while absent
only if included in that effective set. The upstream
[`no policy - use prow jobs` test](https://github.com/kubernetes-sigs/prow/blob/f21dfc59dd24d5f364a427f5d1a9d13ce4d3e598/pkg/config/tide_test.go)
documents Prow behavior; inspected code and tests establish neither execution nor deployed EVPN version.

BGP Cloud Connector has neither optional regex nor skip-unknown-contexts and requires two Prow
contexts. Its unlisted Konflux check blocks once pending or failing but not while absent.
The cluster App reports `Konflux kflux-prd-rh02 / <component>-on-pull-request` and
`Red Hat Konflux / <scenario> / <application>`; optional ITSs report neutral.
List EVPN blocking Konflux contexts in required-contexts. Review renamed ITSs, Components and Prow
contexts; test the expected current-SHA set before checks appear, after commits and after retries.

EVPN builds PR-owned `Dockerfile.ci` and requires `ci/prow/images` plus `ci/prow/verify`.
Its main query needs approved, lgtm, `jira/valid-reference` and verified, with no
required-contexts, skip-unknown-contexts or trusted_apps. The reporting, unconditional main
verify presubmit is natively required; qualify it with repository runs. BGP CC requires only
approved and lgtm. Nudge titles lack Jira keys; retain human reference plus `/verified` or choose
the author exception ([history/current-state sources](ci-source.md#prow-onboarding-history)).

### Who may run pipelines

Trial a fork or external change, its approval and a subsequent commit; verify execution authorization
and current-SHA status. Labels and old `/ok-to-test` approvals are insufficient.
PaC (Pipelines-as-Code) allows organization members, collaborators, branch-push authors
and default-branch OWNERS without approval. Bots alone may receive no Pending status
([rules](https://pipelinesascode.com/docs/guides/running-pipelines/),
[ACL](https://github.com/openshift-pipelines/pipelines-as-code/blob/78992f09a5fe82f0d214db8333c061b08ae6eb86/pkg/provider/github/acl.go)).
In `openshift`, this covers thousands of people; Prow and PaC read the same `/ok-to-test`.
Keep PR pipelines credential-free. SHA-qualified `/ok-to-test` remains GitHub-App-only
Technology Preview ([evidence](source-evidence.md#7-test-backends-require-adaptation-and-lifecycle-ownership)).

### Nudge PR merging

Konflux bots are not organization members. They need human `/ok-to-test` unless trigger configuration trusts the cluster App;
Tide also waits for lgtm and approved. BGP CC trusts neither: nudges #116, #128 and #142 waited 2–8 days.
`openshift-hyperfleet/hyperfleet-operator` on the same cluster trusts `red-hat-konflux-kflux-prd-rh02` and merges that author’s
konflux-nudge PRs after required tests; five of its last six merged within 25 minutes
(`openshift/release` 74128203). Every bootc change needs a nudge before a complete candidate.
Choose automation or owned review with a response target; prove merge policy before auto-merge.

### Credential boundary

Approve source and pipeline revisions before AWS or lab execution, enforced outside contributor code.
Prove unapproved changes cannot mount protected Secrets or select credentialed accounts.
Workload-creation permission can allow both; service-account IAM binding alone approves no
Git revision ([Kubernetes](https://kubernetes.io/docs/concepts/security/rbac-good-practices/#workload-creation)).
Use separate runners or namespaces, or proven admission controls. A
[protected harness](prior-art.md#protecting-credentialed-harnesses) does not approve
credentialed execution of code under test.

### Parallel release lines

Use separate Component sets and Applications in the Application model. Before sharing
versions or groups, prove nudging across two release lines (STONEINTG-1835). Align branches, PaC CEL and labels, nudges,
images and pull secrets, test revisions, RP and RPA mappings and customer channels. Shared registries
do not replace explicit authority over resources and publication. Check source product version against
the intended line; internally matching strings are insufficient (AIPCC-31752).
For generation, change authoritative inputs and review outputs, including task revisions and
upgrade baselines. Rehearse build → nudge → candidate → stage without cross-line updates.
Reuse Portal [version overlays](https://konflux-ci.dev/docs/building/configuration-as-code/#defining-multiple-versions-or-variants-of-an-application)
or [ProjectDevelopmentStreamTemplate](https://konflux-ci.dev/docs/patterns/managing-multiple-versions/),
as OpenPERouter’s KRD tenant `telco-5g-tenant/openperouter-operator` does.
Check ReleasePlan (RP) and ReleasePlanAdmission (RPA) application membership, policy and
destination in configuration CI and release preflight. Test wrong-RPA labels within
one origin: forward resolution skips application allowlists but rejects other origins
(RELEASE-2372). Set an accountable RP author for standing attribution; KRD’s helper can fill it,
but CI checks presence only. Review source and generated values; attribution is not approval.

### Build-to-Snapshot handoff

Test concurrent builds, delayed signing and Snapshot quota or admission failure after build
completion, which Chains and Snapshot creation require. Record the namespace, name, UID, revision
and digest; follow the model’s `appstudio.openshift.io/snapshot` or `snapshots` annotation and verify content.
Use the same producing run for completion and signatures; re-listing may pick older success.
Cover equal timestamps and deleted pre-start runs if using a lookup like Konflux’s probe
(KONFLUX-16041). Monitor `test.appstudio.openshift.io/create-snapshot-status` before pruning.
After missing-Snapshot failure, restore capacity and explicitly reconstruct from retained
verified outputs or rebuild; pruning implies no automatic recovery. Requalify the recovered
candidate ([controller](https://github.com/konflux-ci/integration-service/blob/11cc455b/internal/controller/buildpipeline/buildpipeline_adapter.go)).

### Generated PipelineRuns and resolvers

Tekton [substitutes without escaping](https://tekton.dev/docs/pipelines/variables/).
Pass external values through environment variables or arguments, quote them when used, validate constrained inputs and avoid
eval or insertion into script source. Test quotes, newlines and metacharacters. Managed catalog tasks
are moving to versioned, unit-tested scripts (RELEASE-2455).

`build.appstudio.openshift.io/request: configure-pac` opens a pull request with generated default
`.tekton/<component>-pull-request.yaml` and `.tekton/<component>-push.yaml` files; `configure-pac-no-mr`
requires hand-written files ([creation](https://konflux-ci.dev/docs/building/creating-github/)).
Customize those files for hermetic, privileged-nested bootc builds, RPM prefetch, paths,
nudges and BIB wiring. These generated files run only for authorized submitters or after authorized `/ok-to-test`
([authorization](#who-may-run-pipelines)).
Inspect cluster-generated PR and push files and exact bundles. Validate against KRD schema
and deployed CRDs independently (KONFLUX-15811, RELEASE-2827).
For an EE generation step like `run-script-oci-ta`, first prove trusted-artifact and prefetch handoff and
base attribution in a throwaway Component. Pin bundles through the approved mechanism;
build-definitions external-task YAML contains reference stubs, not Task definitions.

Prove updater discovery for BIB wrappers, Git tests, nested bundles and script images.
MintMaker defaults to `.tekton/`; qualify native managers and file patterns first.
Use a [custom manager](https://docs.renovatebot.com/modules/manager/regex/) only for a
reproduced, budgeted gap with seeded proof; approved manual ownership is an alternative.
Use one updater per pin. Enabled ansible-galaxy and github-actions managers can update collection
dependencies and SHA-pinned workflows, including `release_ah.yaml`. Prove update proposals and rebuilds
or assign a manual cadence. Regenerate compiled locks; input-only changes leave CI on old
versions. RHAI AIPCC-31900 and AIPCC-30134 show automation can miss references
([scope](https://konflux-ci.dev/docs/mintmaker/default-config/),
[references](https://docs.renovatebot.com/modules/manager/tekton/)).
Monitor actual updates and rebuilds, not webhooks; investigate repeat updates and branch lifecycle
when needed (KFLUXSPRT-7906 and KFLUXSPRT-9022).

Canary PR-only Pipeline and Task markers and resolved SHAs, including nested references.
Pinned revisions receive no rewrite; other behavior depends on the unchecked deployed version
([history](source-evidence.md#pr-test-resolver-history)).
Keep unapproved PRs credential-free; release tests use approved immutable revisions
([resolver](https://tekton.dev/docs/pipelines/git-resolver/),
[implementation](https://github.com/konflux-ci/integration-service/blob/11cc455b/tekton/integration_pipeline.go)).

See [evidence visibility](#evidence-visibility) for release-preflight retrieval and policy proof.
