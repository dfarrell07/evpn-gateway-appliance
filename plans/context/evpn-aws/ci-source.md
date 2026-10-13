# Source CI: the first pull requests

This proposal lists the next source-CI changes, their Make targets and verification. Jira
criteria and [recorded decisions](kickoff-decisions.md) govern scope. Step numbers are stable
references; [later CI](ci-bootstrap-spec.md) covers product tests and release lanes.

Use existing `make verify OFFLINE=1`. Make repair and YAML merged as #9/#10; this branch
retires planning refresh/illustration helpers. [Priority](#priority-after-the-first-batch)
lists the native-linter queue and deferred work.
Keep `verify: check`, `OFFLINE` and `TERMS`, and preserve remaining public-safety/link checks
until replacement or a reviewed scope change qualifies.

Main and recent PRs were rechecked on 2026-10-13; main is `5027816f`. Older measurements retain their own dates and
revisions. Local runtime evidence and deployed Prow execution are recorded separately.

## Where things stand

| Piece | State |
| --- | --- |
| `make check` / `make verify` | Merged [#4](https://github.com/openshift/evpn-gateway-appliance/pull/4): planning checks and public-safety scan; `OFFLINE` skips network checks, `TERMS` adds an external private list |
| Tools | Merged [`5027816f`, Dockerfile.ci](https://github.com/openshift/evpn-gateway-appliance/blob/5027816f0afe669da3ea39b5ecbedd4cc6479ff7/Dockerfile.ci): Python 3.12 base, ansible-core 2.21.4, ansible-lint 26.8.0, yamllint 1.38.0 and Git/jq; #15 adds Markdown; no Gitleaks, lychee or gh |
| Prow | Merged [release#86165](https://github.com/openshift/release/pull/86165): one unconditional verify test; [job/context evidence](#step-0--the-verify-test) owns the build-root and Tide details |
| Product source | Collection [#7](https://github.com/openshift/evpn-gateway-appliance/pull/7) and image [#6](https://github.com/openshift/evpn-gateway-appliance/pull/6) are open; #3 closed as superseded on October 9; [import qualification](#current-import-readiness) owns dated revisions and findings |
| Runner migration | Repository #8/#12 and [release#86670](https://github.com/openshift/release/pull/86670) merged. Current #7 has successful `images` and `verify` runs on the PR-built `Dockerfile.ci` runner; [rollout evidence and limits](#pending-test-image-migration) apply to tool packets |

[PR #9](https://github.com/openshift/evpn-gateway-appliance/pull/9) merged at `815196f3` and
[PR #10](https://github.com/openshift/evpn-gateway-appliance/pull/10) at `be973fb5` on 2026-10-08.
The merged [Makefile](https://github.com/openshift/evpn-gateway-appliance/blob/be973fb579a3364ee0ba5c147d6caeb3e5253b84/Makefile)
propagates failed Git selection and runs YAML lint as a direct `check` prerequisite.
Their packets retain successful current-SHA Prow runs. Merge occurred, but safe negative
canaries and observation of missing/failed-context rejection remain separate evidence.

The original scanner has separate input limits. At merged
[`306b8fe8`, `tools/check-public-safe.py`](https://github.com/openshift/evpn-gateway-appliance/blob/306b8fe8a68cd878a9b8272b5329e5a6b8ac1e92/plans/context/evpn-aws/tools/check-public-safe.py)
it skips missing/non-file inputs, files over 2,000,000 bytes, known binary suffixes and
inputs with an early NUL byte; it also skips every rule on an inline approved line.
Host controls on 2026-10-07 returned 0 for a missing selected file and an oversized text
file containing a reserved-domain email. Step 0a fixes producer status, not those omissions.
Preserve existing coverage, record these limits during import review, and qualify the
independent native credential consumer before claiming additional provider coverage.

## What makes a CI pull request clearly correct

1. **Complete feature per PR.** Include its tool pins, configuration, targets, source fixes
   and verification. Use atomic commits when useful; split PRs for independent work or
   genuine external prerequisites.
2. **Logic in Make.** Add a target and direct `check` prerequisite in `rules.mk`; preserve
   `verify: check`. Set the target's shell options and use Git-selected working inputs.
   Explain non-obvious filename semantics beside the recipe; preserve producer and batch failures.
3. **Qualify the actual image.** Pin required tools in the feature PR's `Dockerfile.ci`.
   Prow builds that runner. Record the image digest and [candidate-image results](#proof-recipe),
   then the submitted-SHA Prow result.
   [Runner evidence](#pending-test-image-migration) records the base-image limits.
4. **Green on the guarded tree.** Prefer source improvements to changes that merely silence
   lint. Use bounded, owned native exceptions for intended syntax; test normal examples, including
   common aliases. Wait for source fixes owned by another PR before enabling the gate.
5. **Prove rejection at the changed boundary.** Run clean and seeded-failure inputs through
   the target and shared gate in the selected image. Runner, context or merge-wiring changes
   also need deployed failure proof; see [proof scope](#proof-recipe).
6. **Fail closed.** Missing tools, unreadable required inputs and unresolved ranges fail.
   Required artifact/content checks reject empty results.
7. **Offline merge gate.** Keep online links, fresh advisories and version freshness in a
   qualified full or scheduled lane. Image installation still needs the network.
8. **Required Prow context.** Keep verify unconditional, including Markdown changes. A
   separate job needs a [measured reason and handoff](#where-a-check-runs).
9. **Keep custom logic small.** Prefer maintained tools and native configuration. Record
   necessary glue in the [budget](#custom-code-budget); preserve coverage when replacing tools.

Cite tool source by resolved commit SHA, with its version and qualification date in prose.
The merged [`306b8fe8` pin helper](https://github.com/openshift/evpn-gateway-appliance/blob/306b8fe8a68cd878a9b8272b5329e5a6b8ac1e92/plans/context/evpn-aws/tools/check-pins.py)
checks hexadecimal revisions only: a qualified nonexistent ShellCheck path under `v0.11.0`
passed with zero pins; the same path under the resolved commit failed, and the real manual
passed. A resolving citation still proves neither its claim nor deployed capability.

### Pending test-image migration

Rechecked 2026-10-13: repository #8 added the runner recipe; #12 merged at `5027816f`
and [release#86670](https://github.com/openshift/release/pull/86670) merged. The merged
[`fbf3035d`, config](https://github.com/openshift/release/blob/fbf3035dcf9869169a86a3658d74085119487570/ci-operator/config/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main.yaml)
uses `build_root.from_repository`, builds `ansible-test-runner` from PR-source
`Dockerfile.ci`, and runs `make verify OFFLINE=1` there. Generated jobs report required
`ci/prow/images` as well as `ci/prow/verify`. The heading is retained for existing citations.

Collection #7 `7b82f9f3` has successful deployed
[images](https://prow.ci.openshift.org/view/gs/test-platform-results-public/pr-logs/pull/openshift_evpn-gateway-appliance/7/pull-ci-openshift-evpn-gateway-appliance-main-images/2109996973204443136)
and [verify](https://prow.ci.openshift.org/view/gs/test-platform-results-public/pr-logs/pull/openshift_evpn-gateway-appliance/7/pull-ci-openshift-evpn-gateway-appliance-main-verify/2109996973221220352)
runs. This supplies positive execution evidence for the switched runner and collection
checks, not deployed negative/Tide-boundary qualification or product behavior. Old
`Dockerfile.root` measurements below retain their dates and are not current runner proof.

Install tools and enable their checks together in the feature PR; Prow builds its
`Dockerfile.ci`. Complete Markdown [#15](https://github.com/openshift/evpn-gateway-appliance/pull/15)
replaces the closed tool-only #11; its current-SHA image/verify evidence remains pending.
[#13](https://github.com/openshift/evpn-gateway-appliance/pull/13) remains open at
[`1614d9c5`, deletion](https://github.com/openshift/evpn-gateway-appliance/commit/1614d9c51f5e3235babe45ef93e8d10d17a8d46e);
its October 13 image build succeeds, but the reported verify run predates the switch.
Recheck current-SHA image/verify execution on the switched runner before treating root
retirement as qualified; migration merge-boundary proof remains separate.
No third image or per-tool job is needed.

Merged [#12 Makefile](https://github.com/openshift/evpn-gateway-appliance/blob/e877d7fbf4d40a24251ba340af95f8d6d8117da4/Makefile)
delegates local commands to the image by default and puts the real targets in `rules.mk`.
Use `USE_IMAGE=0` for host checks and authenticated network checks; the default container
path has neither `gh` nor its authentication. `EGA_IN_CI_IMAGE=1` makes the Prow runner
invoke targets directly. Add consumer recipes to `rules.mk`, preserving host working
inputs, `OFFLINE` and external `TERMS`; tool work does not need another delegation layer.
Review build-context exclusions independently: the hand-maintained `.dockerignore` must
not hide tracked required inputs or include ignored local material. Keeping `.git` for
selection includes local metadata/history in the image; decide the necessary context
before publishing a local image. Linked worktrees need the host path or the staged-export
recipe below: copying their `.git` file leaves its external Git directory unavailable in the image.

Keep Git's ownership protection. The merged `safe.directory '*'` trusts every repository;
use matching clone/runtime ownership or a justified exact-path exception if a real job needs
one. The local export proof needs neither. Record the real runner UID, source directory and
reachable PR base before claiming scan/history coverage. Coordinate rollout so release config
does not consume an absent repository file, then retire the unused root and duplicate pins.

## Where a check runs

Cheap offline checks run once as direct prerequisites of `check` in existing Prow `verify`.
Keep its recipe, `verify: check`, `OFFLINE` and `TERMS`. Native Make handles shared and parallel
execution; each target chooses its own shell options. No second aggregate or recursive runner.

A feature PR adds its required tools, target and `check` prerequisite together.
Its current-SHA clean Prow result proves execution; seeded failure in the selected image
proves rejection. Runner/context changes also need deployed failure proof; configuration
validation alone does not prove execution.

Split only for measured runtime, reliability, resource or privilege needs, or a network schedule.
The historical verify rehearsal took 7 min 23 s, mostly preparing source, so short linters alone
supply no reason. Follow [7b's native handoff](#step-7b--the-named-yaml-prow-job): prove the new
required context before removing shared execution, with one final execution and no coverage gap.
Steps 8b/10b/11c/13b refer to that same conditional procedure.

## The sequence

### Review order for the first batch

| PR / step | Useful result | Scope and proof |
| --- | --- | --- |
| [#9](https://github.com/openshift/evpn-gateway-appliance/pull/9) / 0a | Failed Git selection fails the existing public-safety gate | Three Make lines; existing Bash/image/job; reproduce the failed producer and preserve clean checks |
| [#10](https://github.com/openshift/evpn-gateway-appliance/pull/10) / 7 | YAML parse, duplicate-key and undefined-alias errors fail `verify` | Make target/prerequisite plus four-line `.yamllint`; yamllint already pinned; clean tree, ordinary and merge-key duplicate fixtures |

Both use the existing image/job and independent scoped recipes. YAML protects ten examples
with parse/key/alias rules, without style policy. [Completion](ci-bootstrap-spec.md#source-ci-completion)
owns the current-SHA positive/negative gate evidence.

#### Comparing review cost and tool fit

Count installation, configuration, input-selection glue and source fixes together. A passing
spike or peer configuration alone does not justify adding a tool.

| Work | Smallest useful approach | Boundary |
| --- | --- | --- |
| Planning helpers | Native `acli` replaces retired refresh code; basic Ruff/ShellCheck cover retained checks | Blocked migrations have no removal date; maintain the checks while they remain in CI |
| Public safety and links | Qualify native Gitleaks/lychee against useful existing coverage | Retain current checks while documented gaps remain; no custom adapter |
| Collection code and artifacts | Native ansible-lint, then build/install/discovery | Reviewed import/dependencies first; syntax is already part of lint |
| Maintained scripts and image source | ShellCheck, hadolint, Ruff when source justifies them | Select the actual persistent input, not a mandatory tool suite |
| Documentation | Select one Markdown engine; Codespell if its value justifies the consumer | Runtime, config and literal-input proof count toward review cost |

Peer configurations are examples, not an EGA tool mandate:
[`tmt` `8241dea2`, hooks](https://github.com/teemtee/tmt/blob/8241dea2a21e4de6dc9f4fddc8b463946f15b471/.pre-commit-config.yaml),
[`bootc peer` `ee6c9d81`, hooks](https://github.com/ansible-automation-platform/automation-portal-bootc-container/blob/ee6c9d81265b96f475d29b79b63d6e92c9b81ea5/.pre-commit-config.yaml),
and [`AAP pipelines` `b09356db`, Makefile](https://github.com/ansible-automation-platform/aap-konflux-pipelines/blob/b09356dbc675aa404bfcd7f732a23d8c2b0c40d1/Makefile).
Use the selected packet's native rules and proof; do not copy peer suppressions or scaffolding.

### Priority after the first batch

Start with Markdown, `Dockerfile.ci` and retained helpers already on main. Markdown
[#15](https://github.com/openshift/evpn-gateway-appliance/pull/15) is a complete draft; obtain
current-SHA image/verify results before merging. Extend product lint as reviewed inputs arrive.
Scanner/link migrations and plan tooling do not block those checks.

| Order / work | Useful result | Smallest next change |
| --- | --- | --- |
| In review: Markdown (6a/6) | Catch structural mistakes in the maintained plans | Complete feature #15; current-SHA Prow results pending |
| Ready now: retained helper code (8/15) | Catch shell quoting and Python syntax/common errors before editing existing custom checks | One helper-lint feature with required pins and native Git-selected targets; basic rules, no new wrapper/framework |
| Ready now: active CI Dockerfile (13) | Catch Dockerfile and embedded shell mistakes before adding more image logic | Pin hadolint, then lint `Dockerfile.ci` with reviewed file-specific exceptions; no payload inventory validator |
| On collection import: Ansible (12a/9) | Reject unknown modules, invalid task structure and common coding mistakes | Qualify the four Galaxy dependencies in the selected image, then native offline strict basic lint; broaden the same target after finding review |
| On product scripts: extend ShellCheck (8) | Apply the same shell rules to build/runtime scripts | Add scripts such as #6's `payload-load.sh` to the existing Git-selected target after review; no second tool/job |
| After initial lint: native collection smoke (11/12), role test (L5), image build (L6) | Show shipped roles exist, invalid inputs fail before changes, and the selected image recipe builds | One useful native smoke/scenario/build at a time, with each lane's own inputs and runner; no destination certification or tenant prerequisite for local proof |

Rows sharing ready inputs are independent; they do not impose a serial tool suite.
Prioritize pipeline-status and permission findings when broadening Ansible lint; the dated
20 production warnings need review, not 20 assumed functional defects. Product hadolint
extends the existing target after source/findings qualify. Packaging can proceed while
unrelated behavior fixes are reviewed; lint success does not prove deploy behavior.

The following work is outside that initial queue:

- Temporary refresh/illustration helpers (4) are retired in this branch; preserve remaining
  working checks. This cleanup needs no new tools and is independent of lint additions.
- Codespell (5) still needs concrete spelling value beyond structural Markdown lint.
  Neither a successful spike nor peer adoption alone selects a consumer.
- Native provider-credential lint (1s) is a useful later security proposal if the team wants
  the extra provider coverage. Public-safety replacement/history (1/2), link migration (3)
  and custom inventory assertions (14) remain deferred. Keep existing checks; revisit a
  migration only for a demonstrated maintenance saving or coverage need.
- Native pin extraction (L2) can accompany real tool maintenance; it is not a separate
  prerequisite ahead of product suites. Bot activation needs an owner, supported manifests
  and a demonstrated update path.

[Later CI](ci-bootstrap-spec.md#later-sequence) owns role/build, destination and release
work. No additional framework, formatter, per-tool Prow job or exploratory proof harness
is needed to make these initial changes reviewable.

### Backlog and dependencies

Keep step IDs and headings stable; [priority](#priority-after-the-first-batch) owns order and
each packet owns its inputs/proof. Start implementation branches from main; keep planning
revisions separate from CI changes; feature documentation belongs with its implementation.
Resolve overlapping edits by their intended final behavior, without importing the whole
planning diff. A tool pin waits for a selected consumer with useful maintained inputs.

Tide requires a valid Jira key. CORENET-7615 tracks these notes;
[CORENET-7622](https://redhat.atlassian.net/browse/CORENET-7622) tracks Prow onboarding,
[CORENET-7664](https://redhat.atlassian.net/browse/CORENET-7664) standard documentation/tooling lint,
[CORENET-7507](https://redhat.atlassian.net/browse/CORENET-7507) collection CI and
[CORENET-7506](https://redhat.atlassian.net/browse/CORENET-7506) appliance CI. Agree each new
task/key with its owner; match scope and assignee rather than linking every PR under the
same epic. Verify the PR backlink in Jira before adding a duplicate. This plan assigns nobody;
root YAML alone completes neither product-CI story.
The [later sequence](ci-bootstrap-spec.md#later-sequence) and
[integration gates](pipeline-spec.md#3-integration-gates-and-test-infrastructure) own their actual prerequisites.

## Step specifications

The first batch merged Make-status repair and YAML into the existing gate. Standard code lint
and product checks follow when their own inputs are ready. Numbered specifications are
reference packets, not a requirement to finish every earlier number.

### Step 0 — the `verify` test

[openshift/release#86165](https://github.com/openshift/release/pull/86165) merged on 2026-10-06
at `fa0885dee2391a3be8fa0d514a0e604a043d3054`. Rechecked the merged
[`ci-operator` config](https://github.com/openshift/release/blob/fa0885dee2391a3be8fa0d514a0e604a043d3054/ci-operator/config/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main.yaml),
[generated presubmit](https://github.com/openshift/release/blob/fa0885dee2391a3be8fa0d514a0e604a043d3054/ci-operator/jobs/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main-presubmits.yaml)
and [tide query](https://github.com/openshift/release/blob/fa0885dee2391a3be8fa0d514a0e604a043d3054/core-services/prow/02_config/openshift/evpn-gateway-appliance/_prowconfig.yaml).
These are merged definitions. The repository run below supplies positive deployed evidence;
the failure and merge-boundary proof remains separate. Qualify:

- the original build root used base-branch `Dockerfile.root` (seen in the rehearsal);
  the [October 13 switch](#pending-test-image-migration) now tests PR-built `Dockerfile.ci`;
- the matching main presubmit has `always_run: true`, reports `ci/prow/verify`, sets neither
  `optional` nor `skip_report`, and has no path filter (all true in the generated job). Tide
  derives this required context from the registered job; an absent explicit `required-contexts`
  list does not leave this gate optional ([native policy and evidence](ci-bootstrap-spec.md#tide-and-konflux-contexts));
- the current PR SHA is held while `ci/prow/verify` is missing, pending or failed, and a successful
  current-SHA run permits merge only once the other query requirements are met. Use the standard
  Prow status and Tide evidence; no repository policy script or duplicate context list is needed;

Before step 2, separately confirm the PR base is reachable with
`git cat-file -e "${PULL_BASE_SHA:?}^{commit}"` in the job clone (`rev-parse` alone can echo an
absent full SHA without verifying the object). The rehearsal cannot show that. This range
qualification is a prerequisite for history scanning, not extra instrumentation for step 0a.

**Positive deployed baseline, 2026-10-07 UTC:** PR #6 at `a461e563` passed
[job `2107644298202714112`](https://prow.ci.openshift.org/view/gs/test-platform-results-public/pr-logs/pull/openshift_evpn-gateway-appliance/6/pull-ci-openshift-evpn-gateway-appliance-main-verify/2107644298202714112).
Its logs record base-branch root `306b8fe8` and merged PR source. It ran planning/public-safety
checks, not product build/boot qualification. The later Make/YAML packets record their own
current-SHA passes. Deployed negative/Tide-boundary proof remains outstanding and belongs
with the [selected runner rollout](#pending-test-image-migration) and
[canary procedure](#deployed-gate-canary); it does not require replaying every old rehearsal.
Planning illustrations are retired under [step 4](#step-4--retire-the-python-helpers).

### Step 0a — reliable Make exit status

Preserve the [merged Make-only repair and proof below](#first-implementation-pr--step-0a); the existing
tool image needs no change. New lint and migration targets specify their own shell settings,
so direct invocations also propagate pipeline failures. Declare new targets `.PHONY`.
Keep Git's ownership protection enabled and qualify the actual job clone.

Target-specific `pipefail` does not add fail-fast behavior to compound commands. Later recipes
that share shell variables, a temporary directory or an EXIT trap need one continued shell
recipe, with deliberate shell options or explicit status handling; escape dollars as `$$` in
Make. Step 1's selection, copy, optional `TERMS` check, scans and cleanup share that shell.
No global `.ONESHELL` setting or new wrapper is needed.

### First implementation PR — step 0a

**Merged:** [PR #9](https://github.com/openshift/evpn-gateway-appliance/pull/9) at `815196f3`,
2026-10-08. The
[`Makefile`](https://github.com/openshift/evpn-gateway-appliance/blob/815196f37b23b55d6c27c30b23026c9f99422662/Makefile)
uses private target-specific Bash/pipefail for `check`; other prerequisites choose their own
shell options. Native [`private` semantics](https://www.gnu.org/software/make/manual/html_node/Target_002dspecific.html)
prevent those settings leaking into another target. Preserve this repair and `verify: check`.

Local proof on 2026-10-07 used main `306b8fe8`, GNU Make 4.3, public-UBI image `ec8142d42b88`,
UID 1234 and no network. Empty/partial Git producers exiting 23 falsely passed the original
gate and failed the repair with Make 2. Clean/direct/parallel runs and scanner/TERMS behavior
were preserved; a harmless prerequisite retained its own shell behavior. Its
[current-SHA Prow run](https://prow.ci.openshift.org/view/gs/test-platform-results-public/pr-logs/pull/openshift_evpn-gateway-appliance/9/pull-ci-openshift-evpn-gateway-appliance-main-verify/2108103013976510464)
passed. The [safe deployed failure and merge boundary](#deployed-gate-canary) remain separate
proof; this plan adds no Make change.

### Step 7 — YAML lint with the existing tool

**Merged:** [PR #10](https://github.com/openshift/evpn-gateway-appliance/pull/10) at `be973fb5`,
2026-10-08. The existing yamllint 1.38.0 pin protects Git-selected YAML from parse errors,
duplicate literal mapping keys, repeated merge keys and undefined aliases. Its
[Makefile](https://github.com/openshift/evpn-gateway-appliance/blob/be973fb579a3364ee0ba5c147d6caeb3e5253b84/Makefile)
adds one direct `check` prerequisite; the native
[config](https://github.com/openshift/evpn-gateway-appliance/blob/be973fb579a3364ee0ba5c147d6caeb3e5253b84/.yamllint)
enables `anchors` and `key-duplicates` with `forbid-duplicated-merge-keys: true`.
No tool pin, formatter, schema download or job was added.

The pinned
[`config.py`](https://github.com/adrienverge/yamllint/blob/cba56bcde1fdd01c1deb3f945e69764c291a6530/yamllint/config.py)
and [`linter.py`](https://github.com/adrienverge/yamllint/blob/cba56bcde1fdd01c1deb3f945e69764c291a6530/yamllint/linter.py)
apply only the specified rules plus syntax checking. Explicit config, NUL-delimited Git inputs
and `--` preserve literal/hidden/tracked-ignored paths. Stage deletions before checking.

Local proof on 2026-10-07 used main `306b8fe8` plus 0a/YAML, public-UBI image `ec8142d42b88`,
amd64, UID 1234, no network. Clean direct/shared/parallel runs pass; syntax errors, literal
and merge-key duplicates, undeclared aliases and failed selection fail. Valid merge sequences
and multiple documents pass. The
[current-SHA Prow run](https://prow.ci.openshift.org/view/gs/test-platform-results-public/pr-logs/pull/openshift_evpn-gateway-appliance/10/pull-ci-openshift-evpn-gateway-appliance-main-verify/2108126768677261312)
passed; the [negative Prow canary](#deployed-gate-canary) remains separate.

Keep its boundaries explicit. Pinned
[`key_duplicates.py`](https://github.com/adrienverge/yamllint/blob/cba56bcde1fdd01c1deb3f945e69764c291a6530/yamllint/rules/key_duplicates.py)
compares scalar text: `true`/`True` and `01`/`1` pass although PyYAML collapses them.
A misspelled `kind` also passes. Lint proves neither loaded-key uniqueness nor schemas.
Native `yamllint disable-file` bypasses parsing; other disable directives suppress rules.
Review exceptions rather than adding a policing script. The ten reference examples remain
illustrations, not deployed EGA objects.

When product source arrives, preserve its broader
[ansible-lint-compatible YAML profile](https://docs.ansible.com/projects/lint/rules/yaml/#yamllint-configuration)
in this same target, with Git-selected inputs and explicit config. Remove collection paths from
the root invocation only when the collection invocation also runs. Resolve the
[tracked-input suppression](#current-import-readiness); no duplicate YAML job or parser.

### Step 7b — the named YAML Prow job

**Parked:** cheap checks run in existing `verify`. Split only for measured needs, using the
currently selected runner from the [release config](#pending-test-image-migration).
Use native `make ci-operator-config`, `make jobs WHAT=openshift/evpn-gateway-appliance` and
`make checkconfig`; inspect scoped generated output rather than editing jobs by hand.
The historical procedure is in
[`release` `0f724979`, `Makefile`](https://github.com/openshift/release/blob/0f72497967354022420becb86928c655a2b117c9/Makefile).

Require the new unconditional context's clean/failing current-SHA execution and observed
merge blocking before removing shared execution. Brief handoff overlap is acceptable;
the final configuration runs the check once. Native config validation alone proves neither
command availability nor execution. No named lint job is currently proposed or deployed.

### Step 8 — shell lint with a single tool pin

**Maintained input exists:** this branch retains `tools/check-all.sh` until scanner/link
replacement qualifies; those migrations are blocked, with no agreed removal date. Treat
that wrapper as maintained while it runs in CI. A small ShellCheck consumer can protect it
now and add reviewed product scripts to the same target after import; no new wrapper,
config or job is needed. This is independent of Markdown, collection and image builds.

The dated candidate pin `shellcheck-py==0.11.0.1` bundles ShellCheck 0.11.0. <!-- public-safe: ok: pinned PyPI wheel version, not an address -->
Its offline UID-1234 compatibility proof passed on 2026-10-07; qualify the actual selected
runner when adding its pin and target in the helper-lint feature. Use Git-selected `*.sh`
inputs and
`env -u SHELLCHECK_OPTS shellcheck --norc --`; native `--norc` still inherits that variable.
Merged implementation:
[`aac0823e`, `shellcheck.1.md`](https://github.com/koalaman/shellcheck/blob/aac0823e6b58f8a499e856e93738082691cbf212/shellcheck.1.md).

**Scoped local recheck, 2026-10-12:** ShellCheck 0.11.0 on the host passes this branch
15-line wrapper. A scratch Git-selected Make target/shared verify rejects an
unquoted argument with SC2086; removing it restores clean verify. These are host controls,
not current-runner or deployed proof. Use the [normal proof scope](#proof-recipe) for the
consumer. Standalone shell lint does not inspect shell embedded in Containerfiles/Tekton;
hadolint and the selected future native Task checks own those inputs.

### Step 8b — the named ShellCheck Prow job

**Parked:** a selected ShellCheck consumer runs through existing `verify`. A separate `lint-shell` job
needs measured justification and the [native split procedure](#step-7b--the-named-yaml-prow-job).

### Step 15 — Python lint with Ruff

**Maintained input exists:** this branch retains three Python helpers (public safety,
links and revision pins) because native replacements have unresolved coverage gaps.
Their removal is conditional, not scheduled. Basic Ruff is a small standard check for
those files before further custom edits; it does not require product Python to arrive.
Latest #6 removes its proposed Python helpers; do not restore them just to justify lint.

The dated candidate pin is `ruff==0.15.20`; qualify it in the selected runner before its
consumer. Use Git-selected `*.py` with
`env -u RUFF_OUTPUT_FILE ruff check --isolated --select E4,E7,E9,F --target-version py312 --no-cache --`.
This is syntax/common-error lint, without a formatter, type checker or project config.
Clear `RUFF_OUTPUT_FILE`: the earlier native control reproduced source overwrite despite
`--isolated`. Review inline `noqa` as ordinary source exceptions. Merged implementation:
[`f82a36b6`, `crates/ruff/src/args.rs`](https://github.com/astral-sh/ruff/blob/f82a36b6baf8c0547a17bbde6c0d927ccd45d938/crates/ruff/src/args.rs)
and [undefined-name rule](https://github.com/astral-sh/ruff/blob/f82a36b6baf8c0547a17bbde6c0d927ccd45d938/crates/ruff_linter/src/rules/pyflakes/rules/undefined_name.rs).

**Scoped local recheck, 2026-10-12:** host Ruff 0.15.20 passes the retained
three helpers. A scratch Git-selected Make target/shared verify rejects a seeded undefined
name with F821; removing it restores clean verify. The earlier public-UBI image
`a1b87ada62a7` proof qualified offline unprivileged compatibility and output/input guards,
not the current runner. Requalify the selected installation and relevant controls;
[normal consumer proof](#proof-recipe) applies. Additional security rules need a concrete
finding or requirement; basic Ruff is not a replacement for provider credential scanning.

## Later source checks

[Priority](#priority-after-the-first-batch) owns the queue. These packets are references
for selected work, not another backlog to finish. Preserve existing public-safety/link
coverage while deferred replacements remain unqualified.

### Current import readiness

**PR review, 2026-10-13:** #3 closed as superseded; #7 is open at `7b82f9f3`,
PR #6 at `67524c74`. Product source is proposed, not merged or qualified runtime behavior.
The latest [#7 rules](https://github.com/openshift/evpn-gateway-appliance/blob/7b82f9f3786b73ed5464f8fd30d584c09a76a928/rules.mk)
reconcile the merged delegation layout and preserve `verify: check` and pipeline failure
propagation. They rename root `lint-yaml` and exclude `ansible/` in favor of its strict
YAML invocation; preserve coverage while coordinating future target names.

Current-SHA `images` and `verify` succeed on the switched runner (links in
[rollout evidence](#pending-test-image-migration)); the earlier missing
`ansible.posix.sysctl` failure is resolved. The latest
[`Dockerfile.ci`](https://github.com/openshift/evpn-gateway-appliance/blob/7b82f9f3786b73ed5464f8fd30d584c09a76a928/Dockerfile.ci)
bakes the four Galaxy pins and Builder, uses a throwaway `ANSIBLE_HOME`, makes the
source read-only and returns to a non-root local user. These changes address dependency
availability and image write access. Its
[lint config](https://github.com/openshift/evpn-gateway-appliance/blob/7b82f9f3786b73ed5464f8fd30d584c09a76a928/ansible/.ansible-lint)
still demotes risky-pipe/ignore-errors findings; successful exit alone does not establish
strict production coverage. The persistent `/tmp/ega-collections` and ambient role-discovery
risks remain; use the bounded native artifact recipe below when improving that check.

Latest [#6 image source](https://github.com/openshift/evpn-gateway-appliance/tree/67524c74561280138e12fa55b4439ac131f7f8f7/image)
removes both custom inventory helpers, adds `streams.yaml`, native service files and an
embedded-image alternative alongside host-RPM recipes. It also removes its ownerless
claim that host-RPM FRR is settled. Preserve that reduction in custom scope. Its green
verify still adds no product lint/build target: qualify hadolint, the maintained shell
script and one selected native build before considering residual custom validation.
[Step 14](#step-14--deferred-image-validation) records that boundary.

**Paired import compatibility, source rechecked 2026-10-13:** choose the payload/lifecycle
under decision 10 before calling #6/#7 a working appliance pair. Proposed #6
[`67524c74`, default Containerfile](https://github.com/openshift/evpn-gateway-appliance/blob/67524c74561280138e12fa55b4439ac131f7f8f7/image/rhel10/Containerfile)
installs host FRR, preserves the packaged daemon file and enables `frr.service`.
Proposed #7 [`7b82f9f3`, on-prem role](https://github.com/openshift/evpn-gateway-appliance/blob/7b82f9f3786b73ed5464f8fd30d584c09a76a928/ansible/roles/evpn_onprem_appliance/tasks/main.yml)
selects `frr-container.service`, otherwise starts Podman, and replaces that daemon file.
Its [restart handler](https://github.com/openshift/evpn-gateway-appliance/blob/7b82f9f3786b73ed5464f8fd30d584c09a76a928/ansible/roles/evpn_onprem_appliance/handlers/main.yml)
uses Podman unconditionally; the relay repeats the same lifecycle. The role's package task
also checks `pkg_mgr`, not bootc mutability. Native build/lint success does not settle those
cross-import choices.

An offline core 2.21.4/UID-1234 control copied the source `when` conditions and replaced
only the deployment actions with harmless debug. Synthetic `frr.service` facts select the
Podman fallback. This qualifies condition evaluation, not actual host mutation or service
behavior. Latest #7's deploy playbook already gathers service facts; that alone cannot
repair a different service contract.

After the payload choice, start one installed-collection/built-image host scenario before
adding a broader test matrix: deployment, notification/restart and second convergence must
use the same intended service and preserve its owned defaults. Check the package-mode versus
bootc path and the actual FRR/metrics payload after reboot. This needs an appropriate local
VM/runner, not AWS, an OCP cluster or a new inventory parser. Separate source changes and
one native Molecule scenario supply reviewable progress under 7499/7505/7510; they do not
hold independent lint/packaging or a non-releasing image build open.

**Local import qualification, 2026-10-07:** PR #7
[`55d471e0`, `ansible/`](https://github.com/openshift/evpn-gateway-appliance/tree/55d471e0336fa3c6812fdf88a4ce38732bb7533b/ansible)
passes native YAML lint, build/install and six expected-role discovery in isolated scratch
copies. The unchanged three-tool root lacks required Galaxy collections and fails syntax/lint.
The [Galaxy-only candidate](#step-12a--qualify-the-galaxy-ci-closure) passes all five syntax
checks and strict basic lint, exposing the 20 broader warnings. Packaging requires neither
those dependency pins nor a manifest migration; [its proof](#native-packaging-before-manifest-migration)
and [required-role recipe](#collection-artifact-ownership-in-one-recipe) cover the narrower gap.
These are local offline UID-1234 proofs, not merged product or deployed acceptance evidence.

Older PR #6 `a461e563`/`629d9e67` host hadolint runs failed DL3006/DL3041. The rewritten
Containerfile needs fresh lint/build qualification; do not carry their diagnostics forward as
current results. [Step 14](#step-14--deferred-image-validation) owns the current checker proof.

**Tracked YAML suppression, 2026-10-07:** PR #7's
[`.yamllint`](https://github.com/openshift/evpn-gateway-appliance/blob/55d471e0336fa3c6812fdf88a4ce38732bb7533b/ansible/.yamllint)
ignores `.ansible/`, `.wg-keys/`
and `inventory/hosts.yml`. A harmless duplicate-key fixture force-added at
`.ansible/tracked-proof.yml` is selected by `git ls-files -z -c -o --exclude-standard`, but
`yamllint -c .yamllint --` still returns 0. Remove only that config's `ignore` key in scratch and
the same selected file fails with `key-duplicates` (xargs 123). Git selection already omits
untracked ignored generated files; do not let tool configuration hide tracked inputs. Prefer
removing those tool ignores in the reviewed import when adopting Git-selected invocation,
rather than adding a wrapper or second YAML parser to the gate. The current root packet does
not use those ignores and remains qualified.

**Packaging qualification:** the [manifest spike](#manifest-inclusion-proof) on the current
PR #7 source preserves 17 paths, excludes seeded unwanted files and installs offline without
Galaxy dependencies. The [unchanged-root proof](#native-packaging-before-manifest-migration)
and [one-recipe packet](#collection-artifact-ownership-in-one-recipe) show why native smoke
can land first, with bounded missing-role assertions and per-invocation artifact ownership.
These are local proofs; repeat against the implementation base and actual owning Prow job.

Review #7 with the lint and artifact checks needed for its import. Defer unrelated
Builder introspection and duplicate standalone syntax; native lint already owns syntax.
Split only independently useful work or actual prerequisites.
The latest YAML config removes its `ignore` key, resolving the dated suppression above;
repeat the tracked-ignored failure control if the consumer changes. Replace shared `/tmp`
and source-tree outputs in its proposed packaging targets with the
[one-workspace recipe](#collection-artifact-ownership-in-one-recipe), and use
[isolated expected-FQCN discovery](#installed-role-isolation-proof) rather than a count that
can borrow ambient roles. No tenant, AWS identity or final channel decision is needed
for these native source checks.

### Steps 9 to 12 — the collection

Use [current PR #7 qualification](#current-import-readiness), not the superseded PR #3 baseline.
After reviewed import, prefer Galaxy pins (12a), native basic Ansible lint (9), then
review/qualify safety on that same target before packaging (11/12) in priority. Ready
checks remain independent. Expand to strict production after finding/exception review;
no mandatory intermediate profiles. Run selected checks through existing verify;
standalone syntax (10) is optional.

**Why basic lint first:** YAML accepts unknown module names and conflicting task actions.
Native ansible-lint rejects these, including role entry points. Its maintained
[`basic` profile](https://docs.ansible.com/projects/lint/profiles/#basic) extends fatal loading
checks with common coding rules; its [syntax rule](https://docs.ansible.com/projects/lint/rules/syntax-check/)
invokes Ansible's parser. The current source already passes basic, including its style rules.
A `apt-get` fixture passes `min` but fails `basic`; no additional tool, config or
exception is needed. Start with that baseline instead of spending another PR on minimum-only
coverage. This also avoids a repository-maintained playbook selector/syntax wrapper.

**Why packaging still matters:** a valid `build_ignore` edit can omit a required role while YAML lint,
native build/install and the proposed classifier all pass. The bounded required-role check
rejects it. The tools are Ansible's native
[collection builder/installer](https://docs.ansible.com/projects/ansible/latest/cli/ansible-galaxy.html#collection-build)
and [role documentation CLI](https://docs.ansible.com/projects/ansible/latest/cli/ansible-doc.html),
already shipped by pinned ansible-core; no wrapper framework or new dependency is needed.
Import review must still establish the approved content list before implementation.

- Step 9 starts with `ansible-lint --offline --strict --profile basic -c .ansible-lint roles playbooks`
  from `ansible/`, in a phony Make target/prerequisite of `check`. Use the reviewed existing
  configuration and native role/playbook discovery; require both source directories and qualify
  the consumer through shared `verify` with clean and harmless broken inputs. No new script,
  profile file, per-playbook loop or baseline is needed. Keep Galaxy dependencies in the selected
  CI image and use a writable temporary native home when qualifying the job UID.
- Next review safety findings and extend the same target with `--profile safety` when
  the pinned-image consumer passes clean and seeded-failure proof. The current
  twelve pipe warnings are in that profile; the eight `ignore-errors` warnings belong to
  `shared`/production. These findings need source review, not a claim that all 20 are
  confirmed functional bugs. `--strict` fails retained warnings; a profile declaration alone
  does not enforce it. Temporary exceptions record owner, reason and expiry beside the
  native exception. Remove the override when strict production qualifies; go there directly
  if ready rather than requiring every intermediate profile. Basic or safety success does
  not complete CORENET-7507. Step 7 owns explicit yamllint; no second YAML gate/config.
- Step 10 retains an [optional native syntax packet](#step-10--a-bounded-playbook-syntax-check)
  for a justified interim/diagnostic need. Do not schedule it alongside step 9 for the same
  inputs. Neither static path executes role argument validation or proves runtime filter
  dependencies; [runtime negative cases](ci-bootstrap-spec.md#test-placement) cover those risks.
- Step 11 adds `check: check-collection`. Native `ansible-galaxy collection build` uses the
  working tree and reviewed native manifest inclusions, without importing a custom archive
  classifier. Require one fresh tarball, root README/runtime and exact task-entry/README
  paths for each approved role; retain its manifest digest with native extraction/hashing.
- Step 12 appends native `--offline --no-deps` installation and expected-FQCN discovery to
  that same recipe before cleanup. Use the [qualified recipe](#collection-artifact-ownership-in-one-recipe)
  and [isolation settings](#installed-role-isolation-proof); limit native discovery to
  `network.evpn_gateway`. No Galaxy dependency download or Builder is needed for this
  metadata/discovery smoke; distlib supports the selected native manifest builder.
  Native offline integrity verification belongs to that same artifact check. Steps 11/12
  describe its parts, not two mandatory consumer PRs; land the complete qualified recipe
  together when ready. Step 11c's job split remains parked.

The initial smoke's build/install success is not full content-integrity evidence:
[the checksum-chain counterexample](ci-bootstrap-spec.md#collection-content-integrity)
shows install accepting altered FILES/payload while retaining MANIFEST. Include native
`ansible-galaxy collection verify --offline` in the initial qualified artifact recipe;
retain the independently tested manifest digest for release identity. If an earlier consumer
has already landed, extend that same check rather than introducing a second target/job.
No new tool, checksum walker or packaging framework is needed.

**Native packaging first, 11a/11b:** current #7 is unmerged, so include the
`distlib==0.4.0` pin (11a), native `manifest` inclusions (11b) and complete artifact
check in the same initial smoke feature.
Review source content and prove exclusions/required-content rejection on the selected runner;
the [current native proof](#manifest-inclusion-proof) covers the latest PR source locally.
Do not introduce the 26-line classifier as a temporary required gate and then schedule a
migration away from it. Native inclusions are packaging configuration, not another validator.

If an import lands the legacy checker first, preserve its working coverage until native
exclusion parity and required-content assertions qualify, then remove it in that same policy
change. Ready role tests do not wait for either packaging path. Steps 11/12 cover build/presence
and isolated install/verify/discovery as one check; split only if a phase is not yet ready.

Use one temporary-workspace recipe for both phases; separate PRs can extend the check without
persistent outputs, locks, phase flags or a new job. Molecule, sanity, importer, controller
dependency validation and publication cover [later contracts](ci-bootstrap-spec.md#collection-and-ee-artifacts);
they do not delay these initial native checks.

### Step 12a — qualify the Galaxy CI closure

Qualify the dependency installation for the collection lint feature, including its pins
and consumer in the same PR. Current #7 already proposes those pins; reuse them after
rechecking the reviewed declarations and selected runner. Use native `ansible-galaxy`;
do not add ansible-builder, a requirements converter or Python SDKs merely to parse playbooks. Qualification on 2026-10-07 uses PR #7
[`55d471e0`, `ansible/galaxy.yml`](https://github.com/openshift/evpn-gateway-appliance/blob/55d471e0336fa3c6812fdf88a4ce38732bb7533b/ansible/galaxy.yml).
Native download resolves its four lower bounds to the following **candidate CI pins**, not
product-supported versions. The downloaded native MANIFEST metadata declares no transitive
Galaxy dependency in any of these four artifacts:

| Collection | Candidate pin | Artifact `requires_ansible` |
| --- | --- | --- |
| `containers.podman` | 1.21.0 | >=2.8 |
| `ansible.posix` | 2.2.2 | >=2.16.0 |
| `amazon.aws` | 11.5.0 | >=2.17.0 |
| `ansible.utils` | 6.1.1 | >=2.16.0 |

Review these versions and their native metadata when preparing 12a; changed declarations or
versions require fresh closure proof before using `--no-deps`. Native
[collection download](https://docs.ansible.com/projects/ansible/latest/collections_guide/collections_downloading.html)
resolves/downloads dependencies and writes an offline requirements file. That is qualification
input, not a generated file to commit or a new CI-side resolver. The proposed image addition is:

```dockerfile
# Continue the existing pinned pip-install RUN with &&, then:
    work=$(mktemp -d) && \
    ANSIBLE_HOME="$work" ansible-galaxy collection install --no-deps \
        -p /usr/share/ansible/collections \
        containers.podman:1.21.0 \
        ansible.posix:2.2.2 \
        amazon.aws:11.5.0 \
        ansible.utils:6.1.1 && rm -rf "$work"
```

The 2026-10-07 public-UBI candidate with those additions passed unprivileged offline
existing checks, all five playbook syntax checks and strict basic lint on #7 `55d471e0`.
The 20 broader warnings remain native rule findings, not all confirmed functional defects.
Requalify current declarations and the selected image before a consumer; latest #7 pins
Podman 1.21.1 rather than this measured 1.21.0 baseline.

**Cache/selection boundaries:** a root-user install left default Ansible temporary paths
unwritable to UID 1234; temporary build `ANSIBLE_HOME` fixes that. Runtime uses a writable
fresh native home, explicit source/system collection paths, a temporary `.cfg` and disabled
Python-path collection discovery. Native lint, rather than a per-playbook wrapper, owns
loading failures. Merged
[`core 2.21.4 config`](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/config/base.yml)
and [lint profiles](https://github.com/ansible/ansible-lint/blob/665d9e07a1943254d2910faffc106adaf7ea7294/src/ansiblelint/data/profiles.yml)
record those settings/profiles; use the selected [step 9 consumer](#steps-9-to-12--the-collection)
with its relevant seeded failure, not a new environment adapter.

The native closure is for static loading. Syntax does not evaluate localhost filters or
dynamic task includes; the collection's `ansible.utils.ipaddr` Python requirements and AWS/
host dependencies need later installed-artifact introspection and real role/EE execution.
No SDK expansion, Builder or custom dependency parser is needed merely to parse playbooks.
A clear separate RUN is acceptable; do not merge image instructions just to satisfy DL3059.

### Step 10 — a bounded playbook syntax check

**Diagnostic only by default:** step 9 already owns native syntax/load checking.
Use `ansible-playbook --syntax-check` to diagnose a selected playbook in the isolated
[12a environment](#step-12a--qualify-the-galaxy-ci-closure), with its fresh `.cfg`, source
role/system collection paths, disabled Python-path discovery and literal localhost inventory.
Syntax mode does not execute validation, filters or role behavior.

The earlier standalone packet qualified fourteen local outcomes on PR #7 `55d471e0`
in the 12a image: five playbooks pass; missing modules, unsupported task attributes,
missing/empty inputs and failed selection fail with isolated settings. This is historical
native input/syntax proof, not a reason for another Make target or job. Keep the unknown-module
failure in the check that owns loading. Add a standalone gate only for a demonstrated
coverage gap that native lint does not own; then qualify its actual selection/wiring.

### Step 10b — the named Ansible syntax job

**Parked:** native lint owns syntax through existing `verify`; step 10 is optional. A separate `syntax-ansible` job needs
measured justification and the [native split procedure](#step-7b--the-named-yaml-prow-job).
A harmless unknown module must fail whichever job actually owns syntax execution.

### Steps 13 and 14 — the bootc image sources

#### Step 13 — lint the existing CI Dockerfile

**Active CI input:** select hadolint for `Dockerfile.ci` when findings justify the feature.
The historical root-only candidate uses
merged [`306b8fe8`, `Dockerfile.root`](https://github.com/openshift/evpn-gateway-appliance/blob/306b8fe8a68cd878a9b8272b5329e5a6b8ac1e92/Dockerfile.root);
product import was not required. Its dated pin was `hadolint-py==2.15.1.2`, bundling <!-- public-safe: ok: pinned PyPI wheel version, not an address -->
hadolint 2.15.1; offline UID-1234 compatibility proof passed on 2026-10-07. Recheck maintained
inputs, findings and the selected runner before preparing the complete lint feature.
The spike used `env -i` with only `PATH` and `LANG`, empty `{}` config through `/dev/stdin`,
`--failure-threshold info --format tty --no-color --`, and a reviewed root-only DL3002 exception.
A later Make target needs its own clean/failing proof on the actual selected files.

The empty literal native config and `env -i` are necessary: config/environment ignore lists
merge, malformed discovered config can fall back to defaults, and Codacy/Code Climate formats
can return success with findings. Merged hadolint 2.15.1 `2eece559` implementation:
[`app/Main.hs`](https://github.com/hadolint/hadolint/blob/2eece55955ced00200be9729e9728cb7dacca505/app/Main.hs),
[`Config/Configuration.hs`](https://github.com/hadolint/hadolint/blob/2eece55955ced00200be9729e9728cb7dacca505/src/Hadolint/Config/Configuration.hs)
and [`Config/Environment.hs`](https://github.com/hadolint/hadolint/blob/2eece55955ced00200be9729e9728cb7dacca505/src/Hadolint/Config/Environment.hs).

**Dated CI-input baseline, host qualification 2026-10-12:** hadolint 2.15.1 from
`hadolint-py==2.15.1.2` ran in a disposable Python 3.12 environment against merged <!-- public-safe: ok: pinned PyPI wheel version, not an address -->
[`8e8bf7d4`, Dockerfile.root](https://github.com/openshift/evpn-gateway-appliance/blob/8e8bf7d47186631e2683e355a65604c9c8e1a3a9/Dockerfile.root)
and [Dockerfile.ci](https://github.com/openshift/evpn-gateway-appliance/blob/8e8bf7d47186631e2683e355a65604c9c8e1a3a9/Dockerfile.ci).
The clean baseline findings and smallest review choices are:

| Input | Finding | Choice before enabling its consumer |
| --- | --- | --- |
| Both CI Dockerfiles | DL3002: final USER is root | Review a CI-file-only exception for the documented build/clone ownership need; it is not a product privilege policy |
| `Dockerfile.ci` | DL3041: git installed through dnf without a version | Pin the package or review a CI-file-only exception for git supplied by the selected base's repositories; retain its effective version with image proof |
| `Dockerfile.ci` | DL3059: consecutive RUN instructions | Permit the clear package/Git/pip separation with a native per-file style exception; consolidation is not a prerequisite for tool pins |

The host run passes with those bounded exception candidates; removing yamllint's pin still
fails DL3013 in both files. These are reviewed options, not approved exceptions, image-build
proof or deployed coverage. Merged #12 changed `Dockerfile.ci`'s base and added a recursion guard; #13 proposes
retiring the old root. Recheck the selected current files instead of copying these old
exceptions. Include tool installation and its consumer in the same feature PR; qualify
the selected image and Git-selected inputs through the [normal proof scope](#proof-recipe).

Keep exceptions specific to the owning CI file. Product Containerfiles never inherit these
DNF/root/style allowances; review their RPM-lock and privilege model separately. A nonexistent
pinned pip version still passes lint, so candidate installation/execution proof remains needed.
Hadolint covers Dockerfile and embedded shell mistakes, not digest/registry policy, bootc
behavior or runtime safety. Older root-only/image spikes do not qualify the active runner.

#### Step 13b — the named Containerfile lint job

**Parked:** selected Containerfile lint runs through existing `verify`. A separate job needs
measured justification and the [native split procedure](#step-7b--the-named-yaml-prow-job).
The safe canary is an unpinned Python tool; it must fail DL3013 in the actual owning gate.

#### Extend step 13 only when product inputs qualify

Product lint is a separate consumer extension after reviewed source and findings qualify.
It follows the product import directly; neither collection packaging nor full Ansible lint
is a prerequisite. Select the imported Containerfiles with Git and fail closed on producer/tool failures. Run them without
the root-only DL3002 exception; retain isolated native configuration/environment handling. Qualify
the actual Make invocation and scope before expanding the check. No additional tool
pin or named job is needed merely to add product inputs to this same check.

Older product runs at `18971323`, `a461e563` and `629d9e67` reported DL3006 (untagged FROM),
DL3041 (unpinned RPMs) and DL3059 (consecutive RUNs). They are dated evidence, not findings on
latest `67524c74`. Requalify that source before extending the check. A DL3041 exception needs actual
RPM-lock consumption proof; DL3059 can be disabled with a reviewed rationale. Hadolint does
not enforce digest/registry policy. Built-image `bootc container lint` belongs with the build.

Step 14 is [deferred separately](#step-14--deferred-image-validation); it does not block hadolint.

### Steps 5 to 8 — documentation and shell hygiene

Markdown draft [#15](https://github.com/openshift/evpn-gateway-appliance/pull/15) contains
installation (6a) and enforcement (6) together; these phase IDs do not require separate
PRs or commits. Use its pinned [Make target](https://github.com/dfarrell07/evpn-gateway-appliance/blob/cbeb2434a4e06f39820c86bfbe835149813124d2/rules.mk),
[native profile](https://github.com/dfarrell07/evpn-gateway-appliance/blob/cbeb2434a4e06f39820c86bfbe835149813124d2/.markdownlint-cli2.jsonc)
and [tool note](https://github.com/dfarrell07/evpn-gateway-appliance/blob/cbeb2434a4e06f39820c86bfbe835149813124d2/ci/markdownlint/README.md)
rather than maintaining a second implementation here. Qualify runtime, inputs and failure
propagation under the [normal proof scope](#proof-recipe). Spelling remains optional.

The [package engines](https://github.com/DavidAnson/markdownlint-cli2/blob/916ad0aaa108c64d294101002066f530ea170b10/package.json)
require Node >=22; [Node's release table](https://nodejs.org/en/about/previous-releases) identifies
22 as LTS on 2026-10-08.
Native [npm ci](https://docs.npmjs.com/cli/v10/commands/npm-ci/) rejects manifest/lock mismatches
and preserves the lock; a top-level global version pin alone does not freeze transitive packages.
Verification uses the installed tool in the existing runner/job.
YAML is already merged; ShellCheck can cover the retained wrapper before product scripts arrive.

#### Qualified documentation targets

Select spelling only for demonstrated value. October 7 local Codespell 2.4.3 controls
found `@` and missing-input gaps; a consumer needs literal `./` filenames and readable-file guards.
Discovered config and write settings still apply with `--config /dev/null`; the tool has
no isolation switch. If selected, review those inputs and verify source stays unchanged.
[Checked source](https://github.com/codespell-project/codespell/blob/57b21406f092110c18776e39b0bda50d37c945c8/codespell_lib/_codespell.py).

The selected Markdown target prefixes each filename with native `:` syntax. NUL boundaries and
`--` alone do not disable glob interpretation: `--` stops option parsing, and an
unprefixed leading-colon filename can check a different file. Native literal mode
rejects missing/unreadable inputs, so no manual file guard is needed.
`--no-globs` disables the top-level `globs` property; it does not isolate native
configuration. Review nested config, ignores, overrides and extensions so they do not
suppress tracked files or enable writes.

MD013 permits long tables; MD010 permits required tabs in Make/diff examples
(including `makefile`/`patch` fences);
only root `CLAUDE.md`'s intentional first-line import gets MD041 exempted. Ordinary prose tabs
and other CLAUDE rules remain checked. No formatter, custom rules or warning baseline.
Keep `fix: false`; native configs remain reviewed inputs, since nested settings can override
it or suppress findings. Qualification must compare source before/after; no config-policing script.
Merged upstream 0.23.3 source:
[`916ad0aa`, `README.md`](https://github.com/DavidAnson/markdownlint-cli2/blob/916ad0aaa108c64d294101002066f530ea170b10/README.md)
and [`package.json`](https://github.com/DavidAnson/markdownlint-cli2/blob/916ad0aaa108c64d294101002066f530ea170b10/package.json).

**Complete Markdown feature, reviewed 2026-10-13:**
[`cbeb2434`, Dockerfile.ci](https://github.com/dfarrell07/evpn-gateway-appliance/blob/cbeb2434a4e06f39820c86bfbe835149813124d2/Dockerfile.ci)
and its [tool note](https://github.com/dfarrell07/evpn-gateway-appliance/blob/cbeb2434a4e06f39820c86bfbe835149813124d2/ci/markdownlint/README.md)
cover the installed tool, required `lint-markdown` gate and locked host setup.
Draft [#15](https://github.com/openshift/evpn-gateway-appliance/pull/15) uses real subsection
headings and retains all existing anchors. Review covered CI integration, correctness/security
and maintainability; its focused controls prove valid fence aliases pass while prose/Bash/YAML
tabs and inline-suppression attempts still fail.
The public base's config and four layer hashes match the
[October 13 Prow build](https://storage.googleapis.com/test-platform-results-public/pr-logs/pull/openshift_evpn-gateway-appliance/7/pull-ci-openshift-evpn-gateway-appliance-main-images/2109996973204443136/artifacts/build-logs/ansible-test-runner-amd64.log).
The rebuilt runner reports Node 22.23.2/npm 10.9.8 and passes 58 direct/shared input,
failure and rule-policy controls, including offline, read-only UID-1234 and parallel
verification. Independent multi-batch probes confirm a defect in either batch fails
the whole target.
Actual feature-SHA Prow execution remains pending; require successful image/verify
jobs before merge. The superseded tool-only [#11](https://github.com/openshift/evpn-gateway-appliance/pull/11)
is closed.

The 2026-10-08 dependency review fixed the
[smol-toml parser advisory](https://github.com/advisories/GHSA-r4xh-jqrq-34v2) with the
qualified native 1.9.0 override. Two advisories remained:
[braces stack exhaustion](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm) and
[KaTeX inherited trust](https://github.com/advisories/GHSA-238p-pmpm-9mq7).
Literal-file controls avoid the recursive braces walkers, but enabled config globs reach
them; this consumer does not render HTML. Its
[pinned parser](https://github.com/DavidAnson/markdownlint/blob/e41e5a40ba934f079da0ffbdea0309869c034d47/lib/micromark-parse.mjs)
uses math tokenization. This is scoped qualification, not a clean dependency audit.
Review config and advisories with real pin updates; no mutable advisory merge gate,
custom integrity validator or permanent dependency-probe harness is proposed.

### Step 3 — check links with `lychee`

**Not selected:** lychee 0.24.2 was locally binary-compatible with public UBI on
2026-10-06, but its literal-input false pass below blocks replacement. Keep the existing
helper. A speculative tool pin, new runtime or filename adapter would add work without
retiring maintained code.

The bounded native candidate used Git-selected working Markdown, explicit
`--config lychee.toml --offline`, `include_fragments = "anchor-only"` and
`no_progress = true`. Broken ordinary anchors and failed input selection rejected, while
no-config invocation disabled fragment checking. These are local mechanism results, not
a ready consumer or deployed coverage. Merged implementation:
[input resolver](https://github.com/lycheeverse/lychee/blob/2bba271688c1abb1503097a064e6c3bc1d1b6a9b/lychee-lib/src/types/input/resolver.rs),
[config loader](https://github.com/lycheeverse/lychee/blob/2bba271688c1abb1503097a064e6c3bc1d1b6a9b/lychee-bin/src/config/loaders/mod.rs)
and [Markdown extractor](https://github.com/lycheeverse/lychee/blob/2bba271688c1abb1503097a064e6c3bc1d1b6a9b/lychee-lib/src/extract/markdown.rs).
Only rendered Markdown links are covered; fenced code is outside that extractor's scope.
Keep implementation citations in prose. Revisit native replacement after the input/auth gaps
qualify, preserving `OFFLINE`, full-mode pin/link checks and failure accumulation.

### Literal Markdown input gap

**Blocking counterexample, 2026-10-06:** lychee 0.24.2 in the independent UBI image,
UID 1234, no network. A tracked `proof[1].md` with a broken rendered anchor passed
Git/xargs and shared verify: lychee warned no files matched and reported zero links.
The existing helper failed; ordinary `proof.md` failed natively. Neither NUL boundaries,
`--`, an absolute path, `--files-from` nor `--skip-missing=false` repaired this.

Merged
[`2bba2716`, `types/input/source.rs`](https://github.com/lycheeverse/lychee/blob/2bba271688c1abb1503097a064e6c3bc1d1b6a9b/lychee-lib/src/types/input/source.rs)
classifies glob characters before literal existence, and
[`resolver.rs`](https://github.com/lycheeverse/lychee/blob/2bba271688c1abb1503097a064e6c3bc1d1b6a9b/lychee-lib/src/types/input/resolver.rs)
expands them. An unmatched escaped glob also passes, so an escaping adapter cannot
supply missing-input rejection. Qualify a native literal mode or fixed release, including
`[]`, `*`, `?`, missing files and relative links/anchors, before replacing the helper.
Keep this migration parked; no filename ban, stdin adapter or second parser.

### Later link replacements

Steps **3b** (online URLs) and **3c** (authenticated revision paths) are references for
revisiting coverage, not scheduled PRs. Existing offline coverage stays; any online lane
runs outside the merge gate. Retire a helper only after a native replacement covers its
useful behavior or maintainers explicitly change that scope.

**Authenticated-path counterexample, 2026-10-06:** lychee 0.24.2 accepted both the cited
private AAP [`47bb13e0` path](https://github.com/ansible-automation-platform/aap-konflux-pipelines/blob/47bb13e0/tasks/validate-compliant-snapshot/0.1/task.yaml)
and a nonexistent path at that revision; authenticated `gh api .../contents/<path>?ref=...`
accepted only the real path. The merged
[`2bba2716`, website checker](https://github.com/lycheeverse/lychee/blob/2bba271688c1abb1503097a064e6c3bc1d1b6a9b/lychee-lib/src/checker/website.rs)
API fallback establishes private-repository existence, not path existence. Adding a token
therefore did not qualify pin parity; no token was passed to PR CI.

The earlier anonymous corpus run also returned private GitHub 404s and site transport
failures. Those do not establish stale citations. Keep native authenticated pin checking
and reject wrong paths/revisions; do not waive a whole host or build a custom API adapter
to complete this migration.

### Step 1s — native credential lint before scanner migration

Consider a bounded native provider check only for additional coverage the team needs
after the initial linters. Gitleaks defaults can detect provider formats missed by the
current helper without porting email/address/private-term policy. Its feature PR needs the
tool pin and selected-image clean/seeded-failure proof; the dated compatibility spike below
is not a ready consumer.

Use Git-selected working inputs; qualify native single-file input behavior, then add only
necessary bounded selection/readability/cleanup glue. Prove the relevant missing/ignored/
symlink and native-bypass cases. Keep matched values and detailed reports out of public
logs. Retain `check-public-safe.py` and `TERMS`; no provider regex catalog, history walker
or public-policy port belongs in this addition.

### Step 1 — scan tracked files with `gitleaks`

**Not selected:** replacing the working 100-line public-safety helper is worthwhile only
when the complete policy/config/glue change reduces maintenance while preserving useful
coverage. Step 1s is independent additional provider coverage; it does not require this
port. The 2026-10-06 Gitleaks 8.30.1/public-UBI offline UID-1234 spike establishes local
compatibility only. Do not prepare a speculative Dockerfile/profile/copy implementation
from it; recheck the selected native engine and runner if the team selects replacement.

The counterexamples below are retained evidence for that decision, not implementation
tasks: inherited exclusions hide public-data rules, broad allowances hide adjacent findings,
separator-consuming matches lose coverage, and redaction leaves some metadata intact.
Working-tree selection, private terms and cleanup also cost glue. Preserve tracked ignored
inputs, distinguish matches/no-match/read errors, and keep findings restricted
([native exit semantics](https://www.gnu.org/software/grep/manual/html_node/Exit-Status.html)).
Require total scope/maintenance benefit and qualified coverage before retiring the helper;
GitHub push protection or a provider-token spike alone cannot establish that parity.

### Scanner profile proof

**Local behavior, 2026-10-06:** Gitleaks 8.30.1 in UBI, UID 1234, offline. An inherited
provider config with a custom email rule passed both email/token fixtures in an SVG,
`poetry.lock`, `go.mod` and a filename containing `gitleaks.toml`. Adding a nonmatching
allowlist did not override inherited exclusions. A separate non-inheriting public
profile failed these cases; the provider profile caught the ordinary Markdown token.

Merged
[`83d9cd68`, `config/gitleaks.toml`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/config/gitleaks.toml)
and [`config/config.go`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/config/config.go)
define and append global exclusions. Use two native profiles over the same selected
inputs, not a config-rewriting script or second extension classifier. Both count in the
budget. Minimal-profile Git controls caught excluded-extension tokens added then removed,
message-only tokens and invalid ranges; an empty valid range passed. This is mechanism
proof, not the complete legacy-rule port or a deployed gate.

### Scanner exception proof

**Local behavior, same image/date:** a generated provider token beside an allowed
reserved email and `gitleaks:allow` passed `dir`, `git` and `stdin`. Native
`--ignore-gitleaks-allow` failed all three. A rule-specific anchored exact email
allowlist accepted that address alone and rejected a different address or adjacent token.
A source-root `.gitleaksignore` still suppressed findings with ignore path `/dev/null`,
including a changed token at the same path/line: reject that file explicitly.

A native allowlist with path and value defaults to OR. `condition = "AND"` passed only
the intended pair and rejected another address beside it. Repeat approved/unapproved
adjacent-value fixtures before retiring the helper. Merged 8.30.1 sources:
[`detect/detect.go`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/detect/detect.go),
[`cmd/root.go`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/cmd/root.go),
and [`config/config.go`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/config/config.go).
These are mechanism controls; exceptions still need review in the selected consumer.

### Scanner boundary proof

**Local behavior, same image/date:** an account-ID regex consuming both delimiters missed
an unapproved second ID after an exempted first ID, separated by space, comma or newline.
A native word-boundary regex with full-value capture caught all three. Gitleaks enumerates
non-overlapping matches before exceptions
([`83d9cd68`, `detect/detect.go`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/detect/detect.go));
a consumed separator cannot start the next match. Retain those combined cases in final
rule-port proof. Neither output printed the values; this does not approve broader matching.

### Scanner redaction proof

**Local behavior, same image/date:** `--redact` in verbose/JSON output still exposed parts
of a synthetic email when an internal domain group became the captured secret. A
noncapturing structure or full-address `secretGroup = 1` fixed that value. Test identifying
pieces, not only absence of the complete original string. A Git JSON report still retained
a token in commit-message metadata; ordinary count output printed neither token.

Merged
[`83d9cd68`, `detect/detect.go`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/detect/detect.go)
selects the capture, and
[`report/finding.go`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/report/finding.go)
redacts `Line`, `Match` and `Secret`, not all metadata. Use native count output and exit
status for steps 1/2; keep detailed scratch reports local. A future published-report
integration needs its own disclosure proof, not a custom sanitizer in this migration.

### Step 2 — scan commits and commit messages

**Parked extension:** history scanning adds coverage beyond today's working-tree scan.
Select it separately after scanner-policy parity (1) and proof that Prow's real clone contains
`PULL_BASE_SHA`; the release rehearsal clones main and cannot prove that range.

The 2026-10-06 gitleaks 8.30.1 scratch qualification found these native requirements:

- Validate `PULL_BASE_SHA..HEAD` (or local `origin/main..HEAD`) with Git before scanning;
  an unresolved range can otherwise pass. No fallback to a shorter range; an empty valid range passes.
- Scan patches and unchanged commit messages through both profiles. `gitleaks git` does not
  read messages; native `stdin` supplies that coverage.
- Include merge-resolution patches with `--diff-merges=first-parent`; `--first-parent` alone
  instead loses side-branch history. A merge-only value added and then removed evades the
  ordinary range scan; the diff flag catches it and retains side-branch coverage.
- Exempt sign-off/co-author email trailers only within the email rule. Filtering whole lines
  hides tokens placed in the trailer's name or after its address. Redaction and reviewed
  exception controls apply to every scan.

Merged implementation evidence:
[`gitleaks` `83d9cd68`, `sources/git.go`](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/sources/git.go),
[native rule allowlists](https://github.com/gitleaks/gitleaks/blob/83d9cd684c87d95d656c1458ef04895a7f1cbd8e/README.md#configuration),
[Git merge-diff options](https://git-scm.com/docs/git-log#Documentation/git-log.txt---diff-mergesformat).
These are qualified local counterexamples, not an implemented target. Recheck tool/Git versions
and the real PR range if this extension is selected; do not add a custom traversal or permanent
fixture runner. Existing public-safety coverage remains enabled throughout.

### Step 14 — deferred image validation

**No custom gate selected.** On 2026-10-12, proposed PR #6
[`67524c74`, `image/`](https://github.com/openshift/evpn-gateway-appliance/tree/67524c74561280138e12fa55b4439ac131f7f8f7/image)
contains no `image/tools/`: the two inventory/update helpers (255 lines total) were removed.
The earlier [`d5fb9fda` checker](https://github.com/openshift/evpn-gateway-appliance/blob/d5fb9fdad3d4bc486ba5f4c145806d64d09a39cb/image/tools/check-image-inventory.py)
had five local false-pass controls (missing build/environment
files, empty inventory, malformed digest and disagreement between YAML/environment inputs).
That historical result supplies no reason to restore it or rewrite it as another validator.

Start with standard hadolint/ShellCheck and a native build of one reviewed recipe, then
built-image bootc lint. Settle payload/base access and choose the maintained recipe before
adding a consistency assertion. Latest #6 contains a default host-RPM Containerfile and
`.rpm`/`.embed` alternatives; neither alternatives nor a successful planning verify settle
decision 10. Prefer one source of build inputs and native updater extraction to a new
inventory resolver or duplicated schema. Only a demonstrated uncovered requirement can
justify a later bounded assertion, recorded in the [budget](#custom-code-budget).

**Current source review, 2026-10-12:** at proposed #6 `67524c74`,
[`Containerfile`](https://github.com/openshift/evpn-gateway-appliance/blob/67524c74561280138e12fa55b4439ac131f7f8f7/image/rhel10/Containerfile)
uses literal `ARG` defaults; Git search of `image/` and Make finds no executable reader of
[`payload-images.yaml`](https://github.com/openshift/evpn-gateway-appliance/blob/67524c74561280138e12fa55b4439ac131f7f8f7/image/payload-images.yaml),
[`payload-images.env`](https://github.com/openshift/evpn-gateway-appliance/blob/67524c74561280138e12fa55b4439ac131f7f8f7/image/rhel10/payload-images.env)
or `streams.yaml`. They repeat or describe values without driving this build. The
[README](https://github.com/openshift/evpn-gateway-appliance/blob/67524c74561280138e12fa55b4439ac131f7f8f7/image/README.md)
still tells users to run the removed inventory/resolver helpers and refers to payload auth
through the unused env file. Ask the source owner to remove or connect those unused inputs
and correct the runnable build/auth command; adding a new checker for those copies would
preserve the duplication. This is source-read evidence, not an executed build.

CORENET-7505's 2026-10-12 read-only criteria still ask for approved pinned images,
metrics extraction and native Ansible health checks; they prescribe no inventory file or
custom resolver. [The image contract](containerfile-refactor-spec.md#component-design)
keeps native consumed inputs and resolved build evidence as the default. A future native
updater needs extraction proof against those exact declarations; the maintainer's comment
about ARG support alone does not qualify the proposed build/pins.

The open [release#86815 build experiment](https://github.com/openshift/release/pull/86815),
[`ac280109`, config](https://github.com/openshift/release/blob/ac2801091c39f2a043ac63df58947b18e3ae1b67/ci-operator/config/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main.yaml),
uses native Prow image inputs and a literal Containerfile to explore payload access.
Its image rehearsal is failed, not a qualified EGA build. Use the experiment to establish
runner/input feasibility; consume the reviewed repository recipe in the lasting lane so
Prow and Konflux cannot silently test different build definitions. Public-base build proof
still does not qualify the authenticated RHEL candidate.

### Step 4 — retire the Python helpers

**Completed in this planning branch, 2026-10-12:** removed `jira-status.py`,
`test-snippets.py` and the wrapper's snippet-test invocation.
Jira refresh uses native read-only [acli commands](context.md#refreshing-requirements-with-read-only-jira-commands).
The examples retain their dated local measurements and are illustrations, not maintained
executable CI contracts. Test actual collection and candidate gates when those land.

`make check`, `verify: check`, `OFFLINE`, external `TERMS` and the remaining scanner/link
calls are preserved. Clean direct/shared checks and seeded scan/link failures qualify this
cleanup; it introduces no tool pin or job. The tools directory now holds only the existing
public-safety, link and pin helpers plus their small wrapper. Retire those only when their
useful coverage has a qualified native replacement or a reviewed scope change.

## Proof recipe

Use the table below to choose verification for the change. Reuse the section's input and
configuration counterexamples where relevant; repeat broader controls when the runtime,
configuration or input selection changes.

| Change | Evidence needed |
| --- | --- |
| New native source check | Representative valid inputs and one seeded failure through its target/shared gate in the selected image; relevant filename/config/batch controls; successful current-SHA Prow image/verify jobs |
| Tool install or bump | Candidate image builds and runs the selected consumer with its seeded failure; native dependency check where applicable; repeat extra controls only for changed runtime/config/input behavior |
| Runner, required context or trigger change | Clean and safe failing deployed execution, plus native Prow/Tide evidence for the changed merge boundary |
| Packaging, runtime or release gate | The relevant missing-content, invalid-input or wrong-subject failure cases; source lint proof cannot substitute for these |
| Planning-only edit | Existing repository checks and review of links, requirements and decision status; no new tool or permanent fixture suite |

A draft PR or a Tide-only status does not prove execution; retain the image/verify job
URLs for the submitted SHA.

Verify the complete feature in its candidate image before submission. Stage the
reviewed files first: the block below exports the index, checks installed Python dependencies
and runs offline verify. Each added check also needs direct-target and shared-gate clean/failing
proof. The local recipe below builds the current `Dockerfile.ci` with its public base;
Prow overrides that base using the merged ci-operator config.

Record the source revision and staged diff, resolved base digest, built image ID,
architecture, tool versions and check statuses in the review. The existing base reference
is a mutable tag and only direct pip versions are pinned; this is not a fully locked,
reproducible toolchain. Image qualification needs no new Make target or Prow job.

The export includes staged changes, not unstaged edits or ignored local artifacts. The developer
target still checks working inputs; apply dirty-input fixtures after preparing the scratch tree.

```bash
set -euo pipefail
proof_src=$(mktemp -d)
trap 'rm -rf "$proof_src"' EXIT
mkdir "$proof_src/src"
git checkout-index --all --prefix="$proof_src/src/"
chmod -R a+rX "$proof_src/src"
podman build -f "$proof_src/src/Dockerfile.ci" --iidfile "$proof_src/image.id" "$proof_src/src"
proof_image=$(cat "$proof_src/image.id")
podman run --rm --network none --read-only --tmpfs /tmp -u 1234:0 \
  -v "$proof_src/src:/src:ro,Z" "$proof_image" bash -c \
  'set -euo pipefail; python3 -m pip check; cp -r /src /tmp/w; cd /tmp/w; git init -q; git add --force --all -- .; make verify OFFLINE=1; git diff --exit-code'
```

Run the block with Bash; fail-fast and the EXIT trap preserve failure through cleanup.
The final native Git diff rejects unstaged changes to exported source files, including
successful autofixes.
Native [`pip check`](https://pip.pypa.io/en/stable/cli/pip_check/) checks installed dependency metadata;
clean versions alone miss absent/incompatible dependencies; earlier UID-1234 controls
rejected both with status 1. The revised block passes clean on 2026-10-13, rejects duplicate
YAML with Make 2 and rejects a successful Markdown autofix with Git diff 1.

The native [`--iidfile`](https://docs.podman.io/en/latest/markdown/podman-build.1.html#iidfile-imageidfile)
selects the exact local build, avoiding a mutable shared tag. `checkout-index` includes staged
files even with `export-ignore`; copying a linked worktree's `.git` leaves an invalid external
path. Force-add only the clean export when reconstructing scratch Git: plain `git add .`
omits tracked files matching ignore rules. A 2026-10-06 broken-anchor control falsely passed
with that omission and failed after force-add. History scanning requires its own real clone.

Keep fixtures outside the repository. To qualify compatibility with a recorded CI base,
match the public image's configuration and every layer digest to the Prow build log.
That identity does not prove registry access, job execution or later mutable-tag contents.
UID 1234/read-only filesystems are stress cases; network isolation rejects hidden downloads.
`:Z` relabels the mounted host path, so mount disposable copies only.

### Deployed gate canary

Use a deployed negative canary when changing the runner, required context, trigger or
status propagation, and when local evidence cannot establish the affected boundary.
Ordinary linter additions to unchanged verify need the selected-image direct/shared
seeded failure and a clean current-SHA Prow run; do not create a separate canary PR for
every tool. Never call a local failure deployed proof.

For the selected deployed canary, use a reserved `example.com` address for the existing
scan, duplicate YAML keys, or an unknown Ansible module. Confirm the expected diagnostic,
not an unrelated setup failure, and record the SHA/job URL. Scanner fixtures and detailed
reports stay local. Keep scratch runners out of the repository.

A future implementation review may use a temporary draft canary PR, closing it unmerged and
keeping fixtures out of the implementation branch. Drafts need a trusted manual `/test`;
they do not receive automatic presubmits under the inspected native trigger behavior above.
Tide's required-context evidence comes from an eligible implementation PR, since a draft's
non-merge alone proves nothing. See [step 0](#step-0--the-verify-test). Include the required tool
pin in the feature PR. If a justified split job exists, prove its failure and coverage handoff.

Retain clean successful current-SHA Prow runs before merging. Earlier green SHAs and deliberately
red canaries cannot supply that evidence.

## Custom-code budget

Count selection glue, exception configuration and assertions as maintenance, even with a
maintained CLI. Keep necessary glue in the owning Make target. A standalone validator needs
a demonstrated residual invariant that the selected native tool cannot express. The table
counts the planning branch's code and bounded proposals; it does not authorize every deferred migration.

| Code or proposed glue | Size / reason | Scope or removal condition |
| --- | --- | --- |
| `tools/check-public-safe.py` | 100 existing lines; working-tree public-safety rules | Retain until [scanner parity](#step-1--scan-tracked-files-with-gitleaks); two profiles/copy/private terms may cost more than retaining it |
| `tools/check-links.py`, `check-pins.py` | 111 + 45 existing lines; local/online links and authenticated revision paths | Retain until literal-input, online and authenticated-path parity (3/3b/3c); no custom escaping adapter |
| `tools/check-all.sh` | 15 existing lines; invokes remaining scanner/link/pin helpers and accumulates failure | Retire with the remaining calls; refresh/illustration helpers removed in this branch (4) |
| Make repair / YAML | Two private shell assignments; YAML has two commands, four config lines and native prerequisite wiring | First batch; native status/parsing, no new program/job/aggregate |
| Collection smoke | One temporary-workspace recipe, native manifest inclusions, expected paths/roles and cleanup | Native builder/install/discovery, then native checksum-chain verification; no new archive classifier or checksum walker; preserve a legacy checker only if it has already landed |
| Native source-check glue | Git-selected inputs, literal arguments, native option isolation/configuration and bounded exceptions | Keep glue in the selected target; the [packets](#step-specifications) own tool-specific scope and proof, without another wrapper or fixture framework |
| Deferred scanner/history | Profile configuration, Git-selected copy/private-term handling, native range/message scans | Parked; full policy/exception/redaction parity and review cost before implementation; no provider catalog or custom traversal |
| Retired `image/tools/*.py` in #6 | Latest proposed head `67524c74` removes 255 lines ([review](#step-14--deferred-image-validation)) | No replacement gate planned; standard lint/build first, native updates separately |
| AWS lifecycle and publication evidence | Reuse backend run records/cleanup and retained Release results; residual resource/lease/readback glue only after coverage proof | No new ledger database/service or broad deletion tool by default; qualified SDK/policy glue stays in the selected lane, not source verify |
| Later runtime/Konflux fixtures | Native Molecule inventory/playbooks for the first selected role; later backend config only where behavior needs it | Reuse native role validation and product health assertions; avoid a separate preflight runner and nox/tmt prerequisite; [test placement](ci-bootstrap-spec.md#test-placement), [custom audit](ci-bootstrap-spec.md#custom-logic-audit) |

Native commands can return success for incomplete artifacts, so the small required-content
and expected-FQCN assertions stay. The proofs below document those specific gaps; their
scratch runners and large exploratory matrices are not ongoing CI infrastructure.

### Manifest inclusion proof

Ansible core 2.21.4 implements native `manifest` inclusions using `distlib`:
[builder](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/galaxy/collection/__init__.py),
[upstream cases](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/test/integration/targets/ansible-galaxy-collection-cli/tasks/manifest.yml).
Include the `distlib==0.4.0` pin with this consumer. The hidden-key fixture
needed `recursive-exclude roles */.*/**`; the default `global-exclude /.*` did not exclude it.
An invalid directive fails natively, but missing runtime metadata still builds and needs
an exact presence assertion. The old classifier accepted misleading root-name suffixes
([legacy finding](ci-bootstrap-spec.md#measured-collection-build-and-import-behavior)).
Review actual approved roles and dependency files; this spike selects neither shipped content
nor a universal exclusion policy.

**Latest-source local recheck, 2026-10-12:** proposed #7
[`d351c2aa`, `ansible/`](https://github.com/openshift/evpn-gateway-appliance/tree/d351c2aa94b4da3069ccc7cf9e582e0180354b1b/ansible)
was built with core 2.21.4/distlib 0.4.0 in a disposable Python 3.12 environment. This is
host tool qualification, not a CI-image or approved shipped-role result. The following
native configuration replaces `build_ignore`; review inclusions as content changes:

```yaml
manifest:
  omit_default_directives: true
  directives:
    - include README.md LICENSE requirements.txt bindep.txt
    - recursive-include meta *.yml *.yaml
    - recursive-include roles *.yml *.yaml *.j2 *.md
    - recursive-include playbooks *.yml *.yaml
    - recursive-exclude roles */.*/**
```

The clean artifact contains required README/runtime and all six proposed role entry points
and READMEs; isolated offline installation/discovery finds their expected FQCN headers.
A root `README.md.extra`, stray text file and nested `.wg-keys/proof.yml` fixture are excluded,
as are inventory/tools/build-cache paths. A missing runtime file still builds and fails the
required-path assertion. Thus native packaging configuration plus small presence assertions
covers the demonstrated gap without a standalone classifier. Requalify those controls in
the selected image/consumer before enabling the gate; no controller-runtime claim is made.

### Native packaging before manifest migration

Historical fallback proof, 2026-10-07: proposed
[`#7 55d471e0 packaging`](https://github.com/openshift/evpn-gateway-appliance/blob/55d471e0336fa3c6812fdf88a4ce38732bb7533b/ansible/galaxy.yml)
worked without distlib/Galaxy pins in the unchanged root, but its custom archive classifier
accepted misleading root-name suffixes. Native build/install also accepted omitted role
content. This explains the bounded assertions and the no-coverage-gap rule if legacy CI
lands first; it does not select an intermediate classifier for today's unmerged import.

### Installed-role isolation proof

In the same local offline proof, a wrong-namespace `ega_fixture` artifact satisfied all six
expected `network.evpn_gateway.<role>:` headers when a correct collection was on `PYTHONPATH`,
even from an empty working directory with only the candidate's fresh install path configured.
`ansible-doc -t role -l` enumerated both collections and returned 0.

`ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false` rejects that false pass while the correct artifact
passes. The merged
[`2.21.4`, `lib/ansible/config/base.yml`](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/config/base.yml)
defines this option, defaulting to true. Use a minimal temporary `.cfg` as well: 2.21.4's
[config manager](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/config/manager.py)
rejects `ANSIBLE_CONFIG=/dev/null` (unsupported extension, CLI 5); a `.cfg` with `[defaults]`
works. The recipe below owns these paths and cleanup; repeat the ambient-artifact negative
case on the implementation base. No custom collection finder or config adapter is needed.

### Collection artifact ownership in one recipe

The recipe uses reviewed PR #7 inputs with native manifest inclusions and the
distlib pin included in its feature. The old unchanged-root proof does not qualify that pin.
One workspace owns build output, install path, config and Ansible cache until the EXIT trap
cleans success or failure. Export its
native settings once for build/install/discovery, and restrict role listing to the candidate
collection. Select one fresh tarball for every consumer; duplicate version literals, persistent
outputs and another Prow job are unnecessary. The assertions name the missing path or role; native verify checks the installed checksum chain.

The artifact recipe below checks 14 paths: root README/runtime and two files per
proposed role. The role list is qualification input, not a shipped-role decision;
production inclusions must separate emulation/test harnesses under CORENET-7515
([handoff](networking-spec.md#required-handoff-to-ciqe)). Controller-dependency files belong to the later
[EE contract](ci-bootstrap-spec.md#collection-and-ee-artifacts), not a fixed-filename smoke test.
The complete qualified artifact form follows; step IDs describe its phases, not mandatory
separate PRs:

```make
COLLECTION_ROLES := evpn_aws_infra evpn_cloud_infra evpn_cloud_workload evpn_health_check evpn_monitoring evpn_onprem_appliance
.PHONY: check-collection
check: check-collection
check-collection: SHELL := /bin/bash
check-collection: .SHELLFLAGS := -euo pipefail -c
check-collection:
	command -v ansible-galaxy >/dev/null; command -v ansible-doc >/dev/null
	work=$$(mktemp -d); \
	trap 'rm -rf "$$work"' EXIT; \
	export ANSIBLE_HOME="$$work/home" ANSIBLE_CONFIG="$$work/ansible.cfg" \
	    ANSIBLE_COLLECTIONS_PATH="$$work/collections" ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false; \
	mkdir "$$work/artifacts" "$$work/collections" "$$work/cwd"; \
	printf '[defaults]\n' > "$$work/ansible.cfg"; \
	ansible-galaxy collection build ansible --output-path "$$work/artifacts"; \
	set -- "$$work/artifacts"/*.tar.gz; test "$$#" -eq 1; test -f "$$1"; artifact=$$1; \
	tar -tzf "$$artifact" > "$$work/files.txt"; \
	for need in README.md meta/runtime.yml; do grep -Fxq "$$need" "$$work/files.txt" || { printf 'missing archive path: %s\n' "$$need" >&2; exit 1; }; done; \
	tar -xzOf "$$artifact" MANIFEST.json | sha256sum | cut -d' ' -f1; \
	for role in $(COLLECTION_ROLES); do for leaf in tasks/main.yml README.md; do grep -Fxq "roles/$$role/$$leaf" "$$work/files.txt" || { printf 'missing archive path: %s\n' "roles/$$role/$$leaf" >&2; exit 1; }; done; done; \
	(cd "$$work/cwd" && ansible-galaxy collection install --offline --no-deps -p "$$work/collections" "$$artifact"); \
	(cd "$$work/cwd" && ansible-galaxy collection verify --offline network.evpn_gateway); \
	(cd "$$work/cwd" && ansible-doc -t role -l network.evpn_gateway > "$$work/roles.txt"); \
	for role in $(COLLECTION_ROLES); do grep -Fxq "network.evpn_gateway.$$role:" "$$work/roles.txt" || { printf 'missing installed role docs: %s\n' "network.evpn_gateway.$$role" >&2; exit 1; }; done
```

**Exact recipe proof, 2026-10-12:** the documented Make block and native manifest
configuration were extracted into a scratch checkout of then-current #7 `d351c2aa` using
core 2.21.4/distlib 0.4.0 on Python 3.12. Direct `check-collection` and shared `verify`
pass. Removing runtime metadata or the monitoring task entry fails with its exact missing
archive path; restored files pass. Every success/failure run cleans its temporary workspace.
This is host proof of the documented consumer, not the selected CI image or deployed gate.

The complete recipe, including native offline verification, was rechecked on the same
current-source/pinned-core host inputs: direct and shared clean runs pass. An installed
README mutation fails verification. A forged tarball changing README and its FILES checksum
while retaining MANIFEST installs successfully, then fails native verification on
`FILES.json`. Every failure cleans its workspace. These controls justify the single
artifact check; they do not establish signatures, publication or the selected CI runner.

The earlier 2026-10-07 legacy-policy/image controls also rejected missing role content,
wrong namespace even with an ambient Python-path collection, and stale-artifact rescue.
Direct/shared/parallel and concurrent invocations cleaned their workspaces. Those controls
explain the native isolation and working-input choices; they are not another required
consumer phase. Use current source for the selected image/Prow proof.

Native `ansible-doc -t role -e main` returns 0 even when an explicitly requested role is missing,
alone or beside existing roles. Thus replacing the expected-header assertions with CLI status
would lose coverage. Merged [`ansible` 2.21.4, `lib/ansible/cli/doc.py`](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/cli/doc.py)
implements both that discovery and the native collection filter. Unfiltered listing warns about
an unrelated malformed collection; filtered listing avoids it. One exported temporary install
path also removes the installer's configured-path warning, without hiding stderr.

Changing README bytes after build without updating FILES checksums fails native installation.
The merged [collection installer](https://github.com/ansible/ansible/blob/997ad6b3491920e355c69eb35614097be9759dca/lib/ansible/galaxy/collection/__init__.py)
checks file hashes; add no second checksum parser or verify phase for that invariant. This is
local artifact consistency, not signatures, publication readback or provenance verification.

Keep the boundary explicit: relocated declared controller files pass; a missing declared
Python file or FRR template also passes this metadata/presence smoke. The later
[Builder/EE contract](ci-bootstrap-spec.md#collection-and-ee-artifacts) and
[Molecule role execution](ci-bootstrap-spec.md#test-placement) cover those risks. Do not add
an EE build, importer, Galaxy dependency download, all-file manifest parser or extra template
allowlist to make this first check claim runtime completeness. Native manifest inclusions
close the demonstrated root-suffix gap; they do not validate template/runtime behavior.
Scratch runners stay outside the
repository; qualify the actual base and current-SHA Prow result before calling the gate deployed.
