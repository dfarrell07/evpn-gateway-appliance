# CI bootstrap specification

The CI design has two separate responsibilities. Build CI must produce the
collection and appliance artifacts from recorded, pinned inputs; integration CI
must exercise the privileged, cloud, and topology behaviours that a normal build
pod cannot.

To add a source CI check now, read [`ci-source.md`](ci-source.md): the first steps, in order, with
proof for each. This document is the contract for the work after them.

## Beyond the first steps

[`ci-source.md`](ci-source.md) is the work list for source CI: what to add first, in what order, with
the proof for each. This document is the contract for what comes after those steps and the
reference behind the tool choices. Nothing below is a first step, and each later row needs an input
that does not exist yet or removes a risk the first steps leave open.

### Key CI infrastructure

State on 2026-10-06.

| Piece | State | Blocks |
| --- | --- | --- |
| Prow onboarding ([#86165](https://github.com/openshift/release/pull/86165): tide, plugins, `ci-operator` config) | Open; builds `Dockerfile.root` as the build root and defines the `verify` test | Every required check |
| Repository settings: secret scanning and push protection | Not checked; needs an organization or repository owner | Provider-token detection at push time |
| Update bot | None configured here. Dependabot version updates already run in the `openshift` organization (`check-payload`'s update runs); Renovate (`mintmaker`) serves Konflux components. Either can read `Dockerfile.root`'s pip pins and image digests | Pins rot without it |
| GitHub Actions | No evidence it runs in `openshift` repositories; request it from the owner only for a hosted lane | Optional rows |
| Konflux tenant and GitHub App (CORENET-7409), AWS test identity, an OCP test cluster | None exist | Rows L5 to L7 |

### Later sequence

Rows follow the numbered steps in [`ci-source.md`](ci-source.md#the-sequence); each assumes them.

| # | Add | Why here | Tools | Done when |
| --- | --- | --- | --- | --- |
| L1 | **Prove the gate**: bot pull requests, retries, replacement commits and path filters cannot slip a change past the required check | A green check that a change can bypass is worse than none | Prow, `tide` | A canary pull request for each case is blocked or runs the job |
| L2 | Update automation for `Dockerfile.root`'s pins and, if Actions is enabled, action SHAs | Pinned tools rot without it | Dependabot or Renovate | A bump pull request opens and passes the gate |
| L3 | Scheduled checks, never merge-blocking: link liveness, pinned-link resolution, fresh-resolution collection compatibility | Results that move without a commit must not fail unrelated pull requests ([what may block](#what-may-block-a-pull-request)) | `lychee`, a scheduled Prow or Actions job | A broken link opens an issue and blocks nothing |
| L4 | Collection checks beyond lint, build and install: docs and license checks, `galaxy-importer`, `ansible-test sanity`, as `antsibull-nox` sessions | Packaging and certification defects the first steps do not see | `antsibull-nox` ([audit row 4](#custom-logic-audit)) | The built tarball imports and every skip has an owner and expiry |
| L5 | Unprivileged Molecule scenarios with idempotence and negative-input cases | Proves role behavior without credentials ([test placement](#test-placement)) | Molecule | Each shipped role has a converge, idempotence and invalid-input scenario |
| L6 | Containerfile build and a Konflux pull-request pipeline, after the public import and the tenant exist | Needs product source and CORENET-7409 | `bootc container lint`, Konflux build tasks | The image builds from pinned inputs and the lints pass or carry dated debt |
| L7 | The simulated EVPN topology lane (CORENET-7508), then candidate gates: disk boot, AWS lifecycle, OCP lanes, release policy | Needs kernel networking and, for the gates, the tenant, credentials and a complete candidate | kind and containerlab as openperouter runs them, or a Konflux VM; the [pipeline plan](pipeline-spec.md#3-integration-gates-and-test-infrastructure) | The lane reports a required, nonzero set of EVPN checks |

Defer: CodeQL, OpenSSF Scorecard, Snyk through `openshift-ci-security` and commit-message linting.
They add signal but remove no risk that the first steps leave open, and the first two need Actions.

### Coverage and tool selection

For each kind of CI coverage this project needs, the tool to use and what was weighed against it.
A pick must be maintained (a release within 12 months and commits within 3), usable as a CLI under
its license, run as a pinned binary or package in `Dockerfile.root`, and preferably already used by
a peer in this plan's ecosystem. Statistics are from the GitHub API on 2026-10-01; "measured" means
run on this tree or a throwaway repository (2026-10-06 for the rows that name a first step). A
coverage type with no row is not needed yet, and only rows that name a step in
[`ci-source.md`](ci-source.md) are first steps; the rest is the reference for later work.

| Coverage | Pick | Considered | Why |
| --- | --- | --- | --- |
| Secrets, tree and history (step 1, 2) | `gitleaks` 8.30.1, with GitHub push protection | **Betterleaks** v2 (same authors; reassess at stable), `trufflehog`, Kingfisher, `detect-secrets` | Peer standard (the closest peer, Konflux's catalog, and `openshift/rosa` and the SRE operators in this organization ship a `.gitleaks.toml`); measured. A static binary, so it copies into the UBI 9 build root from its published image by digest. Betterleaks v2.0.0-rc.1, measured on the same cases, scans commit messages natively (`--include commit-messages`) and fails on an unresolvable range, which removes both Makefile guards, but it is a release candidate, its config needs porting (`allowlists` become `filter` expressions) and `fs` scans `.git` unless a prefilter excludes it. `trufflehog` is AGPL and its verification needs network; `detect-secrets` last released 2024-05 |
| Links (step 3) | `lychee` 0.24.2 | `muffet` (site crawler), `markdown-link-check` | Offline anchors and relative links, retries, host rate limits; measured. The glibc release binary needs glibc 2.39 and UBI 9 has 2.34, so use the statically linked build (the `-alpine` image's binary, or the `musl` release) |
| Markdown (step 6) | `rumdl` with `MD013` off | `markdownlint-cli2`, Vale, `mdformat` | Installs from PyPI as a pinned wheel, where `markdownlint-cli2` needs Node in the build root; measured 2026-10-06: 8 findings in 49 ms, the same class `markdownlint-cli2` reported earlier (peer use: AAP). Vale needs a style guide we do not have |
| YAML (step 7) | `yamllint` (relaxed, 120 columns) | `yamlfmt`, `prettier` | Used by every peer surveyed; formatters only if formatting is enforced |
| Shell (step 8) | ShellCheck 0.11.0 through `shellcheck-py`; differential mode once the prototype's scripts arrive; `shfmt` optional | `bashate` | Standard; the one script in #3 is clean, and differential mode fails only changed lines while the prototype's 16 SC2086 are fixed |
| Spelling (step 5) | `codespell` | `typos` | Measured: `codespell` 1 finding, no false positives; `typos` 9, two real (one `codespell` missed) and seven from truncated hashes and tokens, so it needs a config before it can gate |
| Ansible and collection | Steps 9 to 12: `ansible-lint`, `ansible-playbook --syntax-check`, `ansible-galaxy` build and install. Later (row L4): `antsibull-nox` driving `ansible-test sanity`, `galaxy-importer`, `antsibull-docs`, Molecule and `ee-check` | `tox-ansible`, hand-written workflows | Community-maintained single entry point; `build-import-check` and `ansible-lint` sessions run on a throwaway collection ([audit](#custom-logic-audit)) |
| Jinja templates | `j2lint` | `djlint` | Both used by `tmt`; `j2lint` is the Ansible-oriented one |
| Containerfile and bootc image (step 13) | `hadolint` 2.15.1 (`hadolint-py` on PyPI), then `bootc container lint` with the image build | `dockle` (last release 2025-01), `checkov`, `trivy config` | `hadolint` is the common choice (tmt, integration-service, the catalog); `bootc container lint` checks the image itself |
| Image vulnerabilities and SBOM | Konflux's build-pipeline scanners and SBOM tasks as the gate; `trivy` to cross-check full reports | `grype` with `syft`, Clair | The platform's output is what policy reads; Clair's summary can omit findings with a fix but no advisory link, so compare a second scanner |
| Python and Ansible dependencies | `osv-scanner` on pinned requirements | `trivy fs` | Google-maintained, active, reads lockfiles |
| Kubernetes and Tekton manifests, repository rules | `kubeconform` for schemas, `conftest` (OPA) for repository-specific rules such as no `ENV` in a bootc Containerfile | `kube-linter`, Kyverno CLI, `grep` hooks | A policy language and parsers for Dockerfile, YAML and JSON instead of shell greps (no peer precedent seen; spike before adopting) |
| Prometheus rules and dashboards | `promtool check` and `test rules`; `pint` against live series; `dashboard-linter` | None | `promtool` is the reference; `pint` (Cloudflare, active) catches queries on series that do not exist, which the plan requires |
| FRR configuration | `vtysh -C` syntax check (documented, not run here) and FRR topotests; Batfish as a spike | None | Use FRR's own checks; Batfish (active) analyzes configurations offline but FRR support is unverified here |
| Shell and role tests | `bats-core` for scripts, `tmt` for host-level checks, Molecule for roles | `pytest-testinfra` (last release 2025-03), `goss`, `shellspec` (last release 2021), InSpec | `tmt` is already in the plan's test stack |
| Network simulation and traffic | containerlab, FRR topotests, `iperf3`, `scapy` | `ptf` | The openperouter and OVN-K lanes use them |
| Workflow security (if Actions is enabled) | `zizmor`, `actionlint`, `pinact`, OpenSSF Scorecard | `harden-runner` | Measured on #3's workflow; Scorecard is used by conforma/policy |
| Update automation | Renovate (Konflux's `mintmaker`) for digests and pins; Dependabot where Renovate is absent | None | Dependabot version updates already run in the `openshift` organization |
| Commit hygiene | `commitlint` or a Jira-key check | `gitlint` (last commit 2024-07) | Active, used by openperouter |
| Cloud cleanup | Cloud Custodian (scheduled, tag and age filters) or `aws-nuke` | `cloud-nuke`, `osbuild/cloud-cleaner` (6 stars) | Maintained and policy-driven; no new reaper |
| Release policy and evidence | Conforma (`conforma/policy`, CLI) | Custom scripts | The platform's gate |
| Entry point | `make verify`, one Make target per check | `pre-commit`, per-tool scripts | One command for developers and CI. `pre-commit` hooks are optional for developers; the `gitleaks` hook scans only staged changes and so is no CI gate ([finding](#findings-that-change-the-design)) |
| License headers | REUSE through `antsibull-nox` `license-check`, only if the destination requires it | `scancode` | Not needed for the first gates |

Peers' own CI health, from their last completed default-branch runs excluding Dependabot's:

| Peer | Recent default-branch runs | Use it as |
| --- | --- | --- |
| automation-portal-bootc-container, tekton-integration-catalog, artifact-signer-ansible, ansible-content-actions, kube-burner-ocp | 16/16, 9/9, 35/35, 40/40, 16/16 | Current, healthy models |
| bootc, integration-service, conforma/policy, bootc-foundry | 30/31, 22/23, 31/32, 37/40 | Healthy |
| build-definitions, tmt | 14/17, 21/26 | Healthy, some flakes |
| openperouter (EVPN topology) | 15/32 | The best EVPN topology reference, but its `main` fails about half its runs: budget for flaky e2e lanes, retries and quarantine |
| SDN-migration collection, `redhat-cop/network.bgp` | Last push 2025-07-10, 2025-09-03 | Copy their layout, not their tool versions; neither is current evidence of practice |
| `openshift` Prow repositories (`bgp-cloud-connector`, `check-payload`, `frr`) | Prow, not visible here | Read their `ci-operator` configuration, which is current |

## Required source checks

Provide one version-pinned repository entry point for developers and CI. It must
run secret scanning, YAML lint, `ansible-lint` against the actual collection
paths, playbook syntax checks, argument/preflight unit tests, ShellCheck,
`ansible-galaxy collection build`, and an install smoke test of the built
tarball in a clean environment outside the checkout. Verify archive exclusions,
FQCN imports, dependencies and role-relative paths; running from the source tree
can hide packaging defects. A Makefile is a convenient interface but not a
security boundary: Konflux, OpenShift CI or GitHub Actions can run it when the
chosen image contains the required tools and needs no privileged operations.
The SDN-migration collection runs equivalent checks as scripts in an OpenShift CI
`ansible-test-runner` image built from its `ci/Dockerfile`
([example](prior-art.md#collection-and-lifecycle-references)). If using
ansible-content-actions' reusable PR workflows instead, pin them: at `cbdec1f7`,
`build_import.yaml` installs an unpinned importer, has it build and import a tarball
(`--git-clone-path`) that it writes to `/tmp` and discards, so nothing is retained to
install-test or digest, and never applies its configuration (it writes a literal `\n`
and exports the path only within that step).

Measured on the prototype (`1c8e88873af8`, exported clean, 2026-09-29), before the collection pull
request existed, so the first gate starts from a real baseline, not a guess. The same checks on
#3's head are in [`ci-source.md`](ci-source.md#steps-9-to-12--the-collection):

| Check | Result | Consequence for the entry point |
| --- | --- | --- |
| `ansible-lint` 26.4.0 from `ansible/`, default profile or `--profile production roles playbooks` | Same 113 findings in 16 files: 83 `var-naming[no-role-prefix]`, 12 `risky-shell-pipe`, 8 `ignore-errors`, 7 `name`, 3 other, including a `load-failure` for the `playbook_dir` include | The largest bucket is a mechanical rename; skip only it, with an expiry, and fix the rest |
| `yamllint` 1.38.0, default config | 72 (58 are the 80-column `line-length`) | Ship a `.yamllint`; `ansible-lint`'s own YAML rules flag only one line |
| `ansible-playbook --syntax-check`, all 5 playbooks | Passes, although `amazon.aws` is not installed | `include_tasks` files are not parsed (a static `import_tasks` of the same file fails with `couldn't resolve module/action`), so this proves nothing about dependencies; compare every FQCN used against `galaxy.yml` `dependencies` |
| Collections used, none declared | `containers.podman`, `amazon.aws`, `ansible.posix`, and `community.aws` (teardown only) | Declare them; installed alone the tarball fails on `ansible.posix.sysctl` |
| `ansible-galaxy collection build` with a minimal `galaxy.yml` and no `build_ignore` | Succeeds and ships `inventory/hosts.yml` (public lab IPs), `ansible.cfg` and `.gitignore`. It ignores `.gitignore`, so a git-ignored `.wg-keys/` (the lab role writes it at `ansible/.wg-keys`) ships too | `build_ignore` is a deny list with no negation (see [measured behavior](#measured-collection-build-and-import-behavior)), so also keep shipped content apart from lab files, build from a clean checkout, and fail on any tarball path outside an approved list |
| `detect-secrets` 1.5.0 on the tree | 0 findings | It cannot see the baked `authorized_keys` line or public IPs, so add explicit checks for those (`gitleaks` 8.30.1's default rules also find nothing on this repository's tree; see [maintained tools](#use-maintained-tools-keep-custom-checks-small)) |
| `bootc container lint --fatal-warnings` (bootc 1.16.13) on the built image | Fails on 3 warnings: content in `/run` (`frr`, `pluto`, `rhsm`), `/var/log`, and `/var/cache/dnf` and `/var/lib/dnf` leftovers, despite `dnf clean all` | Fix before making the lint a gate; the build itself needs no privileges |
| ShellCheck | 16 × SC2086, all in `image/build-ami.sh` | Trivial; `hadolint` was not measured |

Review custom Tekton adapters for unsafe parameter interpolation. Tekton performs
[substitution without escaping](https://tekton.dev/docs/pipelines/variables/);
pass external values through environment variables or arguments, quote their use,
validate constrained inputs and avoid `eval` or inserting them into script source.
Keep nontrivial adapter logic in versioned, unit-tested scripts rather than long
inline `script` blocks; the release catalog is moving its own managed tasks that way
(RELEASE-2455). Exercise quotes, newlines and shell metacharacters in adapter input
checks.

Install tooling in the pinned CI image, `Dockerfile.root`, instead of at run time, and record its
tool versions in the pull request that adds each one. `make verify` already fails when a tool is
missing (the shell reports the command not found), so a separate roll-call test is optional; add one
if a stale or incomplete image starts costing long jobs, as BGP Cloud Connector's `e2e-runner-image`
test does ([BGP Cloud Connector
configuration](https://github.com/openshift/release/blob/ff1189c2/ci-operator/config/openshift/bgp-cloud-connector/openshift-bgp-cloud-connector-main.yaml)).
Do not let the test job mutate AWS or depend on a developer workstation.

### Use maintained tools; keep custom checks small

Prefer a maintained tool, pinned in `Dockerfile.root`, to a program this project must keep alive.
The merged `make check` still runs about 480 lines of our own Python
([budget](ci-source.md#custom-code-budget)); steps 1, 3 and 4 of [`ci-source.md`](ci-source.md)
replace them with `gitleaks`, `lychee` and `acli` plus configuration. Anything custom needs an entry
in that budget, with the reason. Evidence below comes from 27 peer repositories'
default branches and their Actions run history on 2026-10-01; a configuration file proves what
authors wrote, not that it runs.

#### Reference implementations to copy

| Aspect | Copy from | What it does |
| --- | --- | --- |
| Secret scan in CI | [tekton-integration-catalog](https://github.com/konflux-ci/tekton-integration-catalog) `gitleaks.yaml` | `fetch-depth: 0`; installs `gitleaks` 8.30.1 and verifies its checksum; `gitleaks detect --redact --log-opts "$BASE...HEAD"`; `.gitleaks.toml` extends the defaults with a path allowlist |
| Entry point | [automation-portal-bootc-container](https://github.com/ansible-automation-platform/automation-portal-bootc-container) (bootc image plus qcow2 and vmdk Components on Konflux; the closest peer) | One `.pre-commit-config.yaml`: pre-commit-hooks (`detect-private-key`, `check-added-large-files`, `check-yaml`), `yamllint` with a relaxed 120-column config, ShellCheck, a local hook rejecting `ENV` in bootc Containerfiles; a Jira-key check on the PR; a strict docs build |
| Many hooks, one file | [tmt](https://github.com/teemtee/tmt) | `ansible-lint`, `codespell`, `hadolint`, ShellCheck, `yamllint`, `ruff`, `zizmor`, `check-jsonschema` |
| Lint, drift and shell in Tekton | [aap-konflux-pipelines](https://github.com/ansible-automation-platform/aap-konflux-pipelines), [build-definitions](https://github.com/konflux-ci/build-definitions) | `make lint` over `yamllint`, Checkton (ShellCheck for scripts inside Tekton YAML), `markdownlint-cli2`, differential ShellCheck, `actionlint`; README-drift checks; every action pinned by SHA with a version comment |
| Collection | [artifact-signer-ansible](https://github.com/securesign/artifact-signer-ansible) (RHTAS) | `ansible-lint` plus `antsibull-docs lint-collection-docs`; build the tarball, then run galaxy-importer on it; regenerate the role README with `aar-doc` and fail on `git diff`; Molecule |
| Hub certification | [partner-certification-checker](https://github.com/ansible-collections/partner-certification-checker) | A Red Hat-maintained reusable workflow of galaxy-importer, `ansible-lint` and `ansible-test sanity`, the checks the Automation Hub import runs; it says it does not cover every certification requirement |
| Required status | [ansible-content-actions](https://github.com/ansible/ansible-content-actions) | `re-actors/alls-green` as the one required check, so a skipped job cannot pass |
| Prow lint and verify | [bgp-cloud-connector](https://github.com/openshift/bgp-cloud-connector), [check-payload](https://github.com/openshift/check-payload), [SDN migration](https://github.com/openshift/network.offline_migration_sdn_to_ovnk) | `container` tests of `make lint` and `make verify` from `src`; scripts in a purpose-built `ansible-test-runner` image; an `e2e-runner-image` roll-call test |
| Source security | [frr](https://github.com/openshift/frr), [microshift](https://github.com/openshift/microshift) | The optional `openshift-ci-security` workflow (Snyk) as a Prow test |
| EVPN topology | [openperouter](https://github.com/openperouter/openperouter) | kind plus containerlab on hosted runners, systemd and boot-mode lanes, `commitlint`, `govulncheck`, `make checkuncommitted` for generated files |

No peer file read uses a link checker or a bespoke public-safety scanner. Several repositories in
this organization ship a `.gitleaks.toml` (`openshift/rosa`, `certman-operator`, `route-monitor-operator`).

#### Findings that change the design

- **Actions in the `openshift` organization.** `openshift/network.offline_migration_sdn_to_ovnk`
  has workflow files and no workflow runs; `frr` and `check-payload` show only Dependabot's own
  runs. The `ansible-automation-platform` and `konflux-ci` organizations run theirs constantly. A
  workflow file in an `openshift` repository proves nothing, and the open collection pull
  request's staged workflow is in that position. Make Prow the gate tide requires, and treat
  Actions as an extra once the owners enable it ([Gate A](kickoff-decisions.md#gate-a--source-ci)).
- **The `gitleaks` pre-commit hook scans nothing in CI.** Its entry is `gitleaks git --pre-commit
  --redact --staged`. On a clean checkout holding a committed credential it exits 0, where
  `gitleaks dir` and `gitleaks git` exit 1. The closest peer's `pre-commit/action` therefore cannot
  see a committed credential through that hook. Run `gitleaks` as explicit CI commands, as the
  Konflux catalog does.
- **`gitleaks` fails open on a bad range and skips commit messages.** `--log-opts
  "deadbeef..HEAD"` and an empty range both print "0 commits scanned, no leaks found" and exit 0;
  a token only in a commit message exits 0. The `secrets` target of
  [step 2](ci-source.md#step-2--scan-commits-and-commit-messages) therefore runs `git rev-list` on
  the range first, failing when it does not resolve (an empty range publishes nothing and passes),
  and pipes `git log --format=%B` to `gitleaks stdin`.
- **The staged workflow breaks this plan's own baseline.** `actionlint` 1.7.12 is clean on
  `ega-ansible-ci.yml`, but `zizmor` 1.30.1 reports 4 high `unpinned-uses` errors, 3
  `excessive-permissions` and 2 `artipacked` warnings, against the [workflow
  baseline](#collection-and-ee-artifacts) below. The SDN-migration collection calls
  ansible-content-actions at `@main`, which is the unpinned pattern to avoid.
- **A required check must not pass because a job was skipped.** Peers use an aggregator job (an
  `alls-green` action, a `merge-gate` workflow); on Prow, tide plays that part and every test
  leaves `optional` unset. Add `merge_group` to every Actions trigger if a merge queue is used.
- **Generated files drift.** Regenerate and `git diff --exit-code` (RHTAS's role README,
  openperouter's `checkuncommitted`, the catalog's README check) for anything produced from
  `argument_specs.yml` or similar.

The picks are in [coverage and tool selection](#coverage-and-tool-selection).

Measured on 2026-10-01 (`gitleaks` 8.30.1, `lychee` 0.24.2, release binaries):

- **lychee offline** reports no errors on this corpus and, on a copy with a seeded bad anchor and a
  missing file, reported both. It reads `lychee.toml`, not a dotted `.lychee.toml`, which it ignores
  silently (a first run with the dotted name checked no anchors). It excludes `http(s)` links
  offline (740 of 1,041 here), so the external pass stays scheduled.
- **Betterleaks v2.0.0-rc.1** (the gitleaks authors' successor; v1.9.0 is the stable line), on the
  same cases with the five custom rules ported: it fails on an unresolvable range (exit 1, where
  gitleaks exits 0), scans commit messages with `--include commit-messages` (v1.9.0 does not) and
  honors a trailer exemption written as a rule `filter`. It also honored `gitleaks:allow` and
  `betterleaks:allow`, redacted output, and found nothing on this tree once a `prefilter` excluded
  `.git`, which `fs` otherwise scans (117 findings from commit author lines). Reassess at the
  stable v2 release.
- **gitleaks** finds a token added and removed within one range, honors `gitleaks:allow`, prints
  only `REDACTED` with `--redact`, and ported rules for email, IPv4 (documentation ranges
  allowlisted), account IDs, internal links and case numbers each fired on a seeded line.
- **Its default rules are entropy-filtered** and find nothing on this tree. A one-character
  token is not reported while a random one is, so tests need random-looking credentials, and the
  custom rules carry the `authorized_keys`, public-IP and account-ID checks that `detect-secrets`
  also missed on the prototype. It also decodes percent-encoding: a link to a file named
  `el98-src%40fips.sh` matched the email rule until one narrow allowlist entry was added.
- **Candidate lint tools on this tree:** `yamllint` default 43 warnings (42 `line-length`);
  `markdownlint` 908 (900 `MD013`); `codespell` 1.

Parity with the Python scanner that [step 1](ci-source.md#step-1--scan-tracked-files-with-gitleaks)
replaces, measured on 2026-10-01 against its own test cases and again on 2026-10-06 with the
drafted `secrets` target (`RANGE` set to the case's commits). Gaps are listed in step 1.

| Case | Result |
| --- | --- |
| Credential added then removed within the range; output never echoes it | Fails, redacted |
| Address in a commit message; sign-off trailer with an address | Fails; passes |
| Public address; the same line with `gitleaks:allow` | Fails; passes |
| Unresolvable range; empty range | Fails; passes (a guard in the Makefile) |
| Whole-repository scan | Covers every file |
| Removal commit scanned on its own range | Not reported by `gitleaks`; not needed, since the addition is in an earlier commit that is either in the range, and caught, or already published |

#### Custom-logic audit

Every place this repository or the plans have us write logic, with the shared tool that replaces it
or the reason it stays. "Run" means exercised on 2026-10-01 in this repository or a throwaway
collection; "docs" means read from the tool's documentation or source and not run here.

| # | Logic | Replace with | Evidence | If it stays, why |
| --- | --- | --- | --- | --- |
| 1 | Secret and public-safety scan | `gitleaks`, GitHub push protection | Run | Patterns for email, IPv4, account ID, internal links and case numbers are declarative rules in `.gitleaks.toml`, not a program |
| 2 | Range and commit-message guards in the `Makefile` (two lines) | Betterleaks v2 once stable (native commit-message scan, fails on an unresolvable range; measured on rc.1, below); until then nothing: the `gitleaks` pre-commit hook scans only staged changes, `trufflehog` is AGPL and verifies against live services, push protection covers provider tokens only | Run | `gitleaks` exits 0 on an unresolvable range (an empty range passing is acceptable: nothing would be published) and does not read commit messages. Delete the guards when Betterleaks v2 is stable and passes the same cases |
| 3 | Link checking, Jira lookup | `lychee`, `acli` | Run | None |
| 4 | Collection lint, docs, license, build, importer, `ansible-test`, Molecule and EE checks, and the glue in #3's workflow | **`antsibull-nox`** (ansible-community; one `antsibull-nox.toml` adds the `lint`, `docs-check`, `license-check`, `extra-checks`, `build-import-check`, `ansible-lint`, `ansible-test-*`, `molecule` and `ee-check` sessions; the same `nox` command runs locally and in Prow or Actions) | Run: `build-import-check` built a tarball and ran galaxy-importer in 32 s; the `ansible-lint` session reported two real metadata findings. Others docs | None, but pin the versions and the importer config for Automation Hub |
| 5 | Tarball allowlist (a few lines) | Nothing found: `extra-checks` flags unwanted files only under `plugins/` (docs), `build_ignore` is a deny list, and the importer accepted a tarball that shipped a stray root file, `noxfile.py` and `antsibull-nox.toml` | Run | Nothing else fails a tarball that ships files nobody approved |
| 6 | Publishing to Automation Hub | `ansible-content-actions` `release_ah.yaml`, pinned by SHA, or the partner-certification-checker for pre-checks | Docs | Only the rebuilt-manifest digest comparison before publish is ours (a few lines) |
| 7 | `TEST_OUTPUT` helper (was a plan snippet) | `make_result_json` in `konflux-ci/konflux-test` `test/utils.sh` (Apache-2.0, bats-tested; validates `result`, writes an ISO timestamp and the counters) | Docs and source read | The fail-closed rule is one comparison: pass `-r FAILURE` when fewer cases ran than expected |
| 8 | Required-evidence and policy gates (named suites, approved revisions, no missing or skipped results) | Conforma rules `release/test`, `release/test_attestation` and `pipeline/required_tasks` in `conforma/policy` | Docs | Only the data (which suites are required) is ours |
| 9 | Lint and tests for any Tekton Tasks we author | `konflux-ci/task-repo-shared-ci` (cruft template: task lint, `yamllint`, Checkton, task tests with `tkn`, trusted-artifact and kustomize checks) | Docs | None |
| 10 | Prow-backed qualification adapter | `openshift/konflux-tasks` (run Prowjob, ephemeral cluster provisioning) | Docs | Case-level result collection and cancellation cleanup, which its stock task lacks (see Test placement) |
| 11 | AWS boot and lifecycle test | `osbuild/cloud-image-val`, MAPT with cloud-importer, the catalog's `kind-aws-spot` provisioner, the tmt and Testing Farm adapter, the RHEL AI test pipelines | Docs | The EVPN-specific assertions |
| 12 | Orphan reaper and exclusive leases | `osbuild/cloud-cleaner`, Cloud Custodian or `aws-nuke` with owner-tag and age filters, scheduled; Boskos for shared Prow labs; per-run ephemeral infrastructure on Konflux | Docs | The ownership tags and the policy, as configuration |
| 13 | Single-appliance health check with stable check IDs | `tmt` tests (stable names, JSON and JUnit results, any guest by `provision --how connect`) as the one definition, reused by Molecule and the candidate boot test | Proposal; spike first | The checks themselves |
| 14 | Dashboards and alert rules | `promtool check rules` and `promtool test rules`; `grafana/dashboard-linter` for dashboards | Docs | None |
| 15 | Simulated EVPN topology and convergence | openperouter's containerlab lanes, FRR `bgp_evpn_mh` topotests, OVN-K EVPN utilities, `kube-burner-ocp` | Docs | The appliance-specific scenarios |
| 16 | FIPS and payload checks | `check-payload`, the `fips-operator-check-step-action`, `bootc container lint` | Docs | None |
| 17 | Customer readback in `finalPipeline` | `skopeo`, `cosign`, `oras`, `ansible-galaxy collection install` with signature verification, Conforma on the published pullspec, `cloudimg` for AMIs | Docs | Composing them into the pipeline |
| 18 | Candidate set check (the Snapshot completeness `jq` sketch) | Nothing found that asserts an exact component set: Conforma validates each Component against policy, and AAP's `select-compliant-snapshot` is specific to its nudge graph | Not run | A short `jq` check on the Snapshot; test it with `bats` beside its script |
| 19 | Publication ledger | The Release object's status, the managed pipeline results and KubeArchive, not a new store | Unchecked | Decide with the release owners before building anything |
| 20 | Tool-image roll-call test (optional; `make verify` already fails on a missing tool) | BGP Cloud Connector's `e2e-runner-image` pattern | Docs | A short shell loop |

Do not enable the workflow staged in #3 (`ega-ansible-ci.yml`): its checks become Make targets run
by Prow ([steps 9 to 12](ci-source.md#steps-9-to-12--the-collection)), and its `zizmor` findings
must be fixed before any workflow holds a credential.

### What may block a pull request

Let only checks that depend on the change and on pinned inputs block a merge. Results that move
without a commit (vulnerability advisories, scanner databases, external-link liveness, latest
versions) would fail unrelated pull requests or get waved through to unblock them. Run those on a
schedule and at the release gate, and file a finding as an issue. The plan already does this for
vulnerability acceptance, a separate gate ([agent
guide](agent-guide.md#verified-facts-that-are-easy-to-get-wrong), Policy row), and for
fresh-resolution compatibility, a scheduled check ([collection
contract](#collection-and-ee-artifacts)). `make verify` follows the split: its link check is
offline, and `make links-online` belongs in a scheduled job.

### The `verify` test

The Prow test that runs `make verify OFFLINE=1` from `src` is defined by the onboarding pull
request ([#86165](https://github.com/openshift/release/pull/86165)); its steps and proof are in
[`ci-source.md`](ci-source.md#step-0--the-verify-test). The reasons behind its shape:

- **Shape.** A container test with `commands` and `container.from: src`, as BGP Cloud Connector's
  `lint` test
  ([configuration](https://github.com/openshift/release/blob/ff1189c2/ci-operator/config/openshift/bgp-cloud-connector/openshift-bgp-cloud-connector-main.yaml)).
  Do not copy its `skip_if_only_changed`, whose `\.md$` alternative exempts every Markdown file;
  here Markdown under `plans/` is what the job checks, so that filter would skip it.
- **Tools.** The build root is this repository's `Dockerfile.root`, built at the base branch's HEAD,
  so a tool added there reaches the job only after that pull request merges: add each tool in its own
  pull request before the check that uses it ([`ci-source.md`](ci-source.md#what-makes-a-ci-pull-request-clearly-correct)).
  The roll-call is optional (see [required source checks](#required-source-checks)).
- **Range.** Container tests receive `PULL_BASE_SHA`; more than a hundred in `openshift/release`
  read it (checked 2026-09-30). The clone may lack that commit, though:
  `openshift-online/ocm-common`'s `commit-validation` falls back to `HEAD~1` when it is absent
  ([configuration](https://github.com/openshift/release/blob/988805e8e926/ci-operator/config/openshift-online/ocm-common/openshift-online-ocm-common-main.yaml)).
  Do not copy the fallback, which quietly shrinks the scan to one commit. The `secrets` target
  fails on a range it cannot resolve, so the job fails until the base commit is fetched. A periodic
  or postsubmit job has no pull request and needs an explicit `RANGE`.

## Test placement

Run lint, schema/preflight, collection build/install, and source scanning in the
normal PR and push CI path. Run Molecule in that path when its selected driver
works unprivileged. Put only tests requiring Podman privileges, systemd, kernel
networking, AWS credentials, physical trunks, Direct Connect, or an OCP EVPN
topology in a dedicated ITS, Testing Farm, or delegated-lab pipeline.

Give every Molecule scenario the same shape. Run the `idempotence` step for each role that
changes a host: 7499 requires idempotent deploy and teardown, and the AWS role's 46 `aws` calls
through `command` make its idempotency hand-built ([source
audit](source-audit.md#aws-role-and-certified-content)). Where a driver cannot support the step,
write the reason beside it and name the lane that covers the property. Keep every mocked
dependency and container-only override in one included file, with a comment naming the lane that
covers what the override hides (kernel VXLAN and bridge behavior, FIPS, SELinux, AWS APIs), so a
green container scenario is not read as covering them. Give validation its own negative
scenarios: an invalid VNI, ASN or transport input must fail before any host change, with the
host left unchanged and the failure report asserted (7499, 7501, 7507).

Define the single-appliance health check once, as `tmt` tests with stable names and the list of
checks a run must report ([audit row 13](#custom-logic-audit)), and reuse it for Molecule verification, the simulated topology, the
candidate boot test ([BIB contract](bib-configuration-spec.md#disk-validation-and-aws-lifecycle))
and the health-check and upgrade templates (7509, 7510). Apply the fail-closed rule for
`TEST_OUTPUT` below: a check missing from the output, or reported only as a warning,
fails the gate. The three-node `health-check.yml` stays a topology test.

CORENET-7508's simulated topology needs kernel networking but no credentials.
Forge-hosted VM runners can run it on every PR: upstream OVN-K runs its `evpn`
lane on GitHub-hosted Ubuntu with kind and an external FRR container
([evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs)).
openperouter, the FRR EVPN router in CNV-91892 and TELCOSTRAT-324, runs containerlab
fabrics there too. Its [CI
matrix](https://github.com/openperouter/openperouter/blob/4d69e363/.github/workflows/ci.yaml)
includes a Quadlet-based `systemdmode` host deployment and a `hostmode-boot` lane
that starts the router from static configuration files without its controller;
both are closer to the appliance and relay than a Kubernetes lane. CORENET-7502's all-active multihoming
fits the same simulation: FRR's [`bgp_evpn_mh`
topotest](https://github.com/FRRouting/frr/blob/7fca2819/tests/topotests/bgp_evpn_mh/test_evpn_mh.py)
dual-attaches hosts to two VTEPs with Linux 802.3ad bonds sharing `ad_actor_system`
and asserts Type-1 routes, ES readiness, MAC learning and DF election. Physical LACP
qualification remains separate.

Those runners also expose KVM: RHEL System Roles tests its networking role in
CentOS Stream 9/10 VMs and bootc containers across an ansible-core matrix
([workflow](https://github.com/linux-system-roles/network/blob/9a4537d21b/.github/workflows/qemu-kvm-integration-tests.yml)).
The `openshift` org enables Actions only when the repository owner requests it
(PCO-1330). Hosted runners give source feedback; they do not qualify the built
candidate. Inside Konflux,
the catalog's `kind-aws-spot` provisioner can host the same topology on an
AWS VM with SSH access (run-owned Secrets; the VM is destroyed by timeout or `deprovision`) ([BIB
contract](bib-configuration-spec.md#verified-task-baseline)).
OpenShift CI's ordinary test pods are unprivileged. Its `nested_podman` step option
runs rootless Podman in a user-namespaced pod with only SETUID/SETGID
([SCC](https://github.com/openshift/release/blob/f348a67312/clusters/build-clusters/build-shared/nested-podman/rbac.yaml)).
That may allow veth, bridge and VXLAN devices inside the pod's own network
namespace, but it cannot load kernel modules; canary it before choosing it over
hosted runners, a Konflux VM or privileged pods on a claimed test cluster.

CORENET-7509's job templates, surveys, webhook trigger, RBAC and approvals need a
running Automation Platform; an EE run cannot test them. Keep them as code in the
collection (certified `ansible.controller`/`ansible.platform` modules; a validated
`infra.aap_configuration` dependency only if the content class allows it) and apply
them to a disposable AAP, either the [containerized
installer](https://gitlab.cee.redhat.com/ansible/aap-containerized-installer/-/tree/6277f6bb)'s
single-host growth topology on a VM or the AAP operator on the OCP test cluster.
AAP's own ephemeral-instance configuration-as-code testing is in progress under
[ANSTRAT-2281](https://redhat.atlassian.net/browse/ANSTRAT-2281).

Ship dashboards and alert rules as versioned source. Check rule syntax and alert
unit tests in source CI with `promtool check rules` and `promtool test rules` (and
`grafana/dashboard-linter` for dashboards), and assert in candidate tests that every queried series
exists on the running appliance.

Place Konflux tests as the [pipeline plan](pipeline-spec.md#3-integration-gates-and-test-infrastructure)
describes: component-context checks for PR feedback, and a required `push`-context
suite on the complete post-nudge candidate. Optional ITSs may give slow PR feedback
but cannot be the only proof of qcow2 boot, raw-to-AMI boot, upgrade/rollback or
EVPN interoperability.

Make each qualification adapter prove its failure path: failed assertion, zero
tests, missing/malformed `TEST_OUTPUT`, skipped task, timeout and credential error.
Konflux reads TaskRun results, accepts `SKIPPED`/`WARNING`, and can pass a successful
pipeline with no test results. Check required task/assertion coverage and truthful
result counters; an aggregate green status is insufficient. Emit results from the
test Task, with infrastructure errors failing the gate, and retain detailed logs.

Emit `TEST_OUTPUT` with `make_result_json` from `konflux-ci/konflux-test` (`test/utils.sh`, in the
`konflux-test` image), not a hand-built JSON string; it accepts only `SUCCESS`, `FAILURE`, `ERROR`,
`WARNING` and `SKIPPED`, writes an ISO timestamp and numeric counters, and has its own `bats` tests.
Make it fail closed with one comparison: nothing ran, or fewer cases than expected, is `-r FAILURE`.
[Controller contract](https://github.com/konflux-ci/integration-service/blob/11cc455b/helpers/integration.go).
For external test backends, verify the actual deployed image/digest and installed
collection from runtime evidence. An override parameter or echoed install command
does not prove the selected candidate ran; reject unverifiable subjects.

For Prow-backed qualification, use an adapter for the selected EVPN job and full
candidate. The stock `run-prowjob` task builds a public GitHub archive URL from PaC
labels, which suits EVPN's public repository, but it selects one triggering
Component, emits no `TEST_OUTPUT`, and leaves the remote job running on interrupt.
Adapt candidate selection and case-level result collection; retain the remote job
ID early and prove bounded cleanup after Tekton cancellation or loss.
Compare the [OpenShift CI examples](prior-art.md#openshift-ci-adapters) before reuse.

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

For log export, pin the task/tools and set a destination with the intended reader
access. Require the expected task/container log inventory, completed collection
before teardown, an explicit incomplete-evidence result on read failure, and
archive digest/readback. Canary a missing pod and failed log read; the stock
[export task](prior-art.md#log-export-and-public-results) can succeed in both cases.

## Collection and EE artifacts

Build the collection tarball from the valid collection root and retain its
`MANIFEST.json` digest, source revision, and build provenance. Validate `galaxy.yml`,
`meta/runtime.yml`, role argument specifications, version compatibility and
exclusion of lab payload, inventory, secrets and build output. Run pinned
`galaxy-importer` against the built tarball with explicit, verified configuration
for the chosen destination/content class. Its default disables `ansible-test`;
a successful local import is not certification. Add the required sanity/core-version
matrix separately, using AAP's agreed requirements rather than stale example pins;
for certified content, the Ansible partner team's SHA-pinned certification checker
bundles importer, production-profile lint and sanity-matrix jobs.
Run the checks below as `antsibull-nox` sessions ([audit row 4](#custom-logic-audit)): its
`build-import-check` builds the tarball and runs the importer, and its `ee-check` builds an
execution environment with `ansible-builder` and runs the collection in it.

### Measured collection build and import behavior

Probed on 2026-09-29 with a synthetic collection (ansible-core 2.21.4, ansible-lint
26.8.0, galaxy-importer 0.4.43); rerun it when those pins move.

- **Exclusions.** `build_ignore` is a deny list of globs. `!` negation is not supported:
  `['*', '!roles', '!meta', ...]` builds a tarball holding only `MANIFEST.json` and
  `FILES.json`. With a deny list, any new file (an untracked `inventory2.txt`, a scratch
  directory) ships by default. The enforceable control is a CI assertion that every
  tarball path is on an approved list.
- **Identity.** Two builds of one tree differ in tarball bytes but produce identical
  `MANIFEST.json` and `FILES.json`, and on this fixture those files were identical across
  ansible-core 2.16.14, 2.18.9, 2.19.4 and 2.21.4. Comparing the manifest digest therefore
  survives `release_ah.yaml`'s unpinned `ansible-core>=2.16` in that case; still record the
  tool version and repeat the comparison on the real collection.
- **Importer verdict.** The importer fails on a `galaxy.yml` without `repository`, a
  missing `meta/runtime.yml` `requires_ansible`, and any role without a README. It only
  warns, and still reports success, for a missing changelog, a module from an undeclared
  collection (`syntax-check[unknown-module]`) and `requires_ansible: ">=2.16"` (its lint
  wants `>=2.16.0`). It did not object to a tarball that shipped an inventory and a private
  key. A passing import therefore proves neither the dependency list nor the exclusions.
- **Installed alone.** The tarball installs, but `ansible-playbook --syntax-check` on a role
  that uses `ansible.posix.sysctl` fails until that collection is installed, so declare
  every collection the roles use.

A tarball assertion that fails on the unfiltered tarball, on stray files and on an empty
collection, and prints the manifest digest to record (adjust the approved list to the
shipped content):

```bash
#!/usr/bin/env bash
set -euo pipefail
tarball=$1
files=$(tar tzf "$tarball")
allowed='^(MANIFEST\.json|FILES\.json|README\.md|LICENSE|galaxy\.yml|meta/|roles/|plugins/|playbooks/|docs/|changelogs/)'
if grep -Ev "$allowed" <<<"$files"; then echo "unapproved paths above" >&2; exit 1; fi
for need in meta/runtime.yml README.md; do grep -qx "$need" <<<"$files" || { echo "missing $need" >&2; exit 1; }; done
tar xzOf "$tarball" MANIFEST.json | sha256sum | cut -d' ' -f1
```

Start from the publication path working collections use in the
[examples](prior-art.md#collection-and-lifecycle-references):
CI on the canonical repository, then a GitHub release published to Automation Hub
by ansible-content-actions' `release_ah.yaml`. This needs Actions enabled on the
repository. Use a SHA-pinned, reviewed copy or
wrapper that compares the rebuilt `MANIFEST.json` digest with the tested one
before `ansible-galaxy collection publish`; tarball bytes legitimately differ
between builds of one commit. Hold the credential in a GitHub environment that
only approved release tags and release owners can deploy. Prefer the workflow's
service-account inputs: a personal offline token lapses unless something refreshes
it, which is why the same repository carries `refresh_ah_token.yaml`. Canary that
an unapproved tag, branch or fork cannot reach the environment and that a
rejected candidate cannot publish.

Workflows this repository owns, such as the wrapper around `release_ah.yaml` and any scheduled
check, need a baseline before they hold a credential: least-privilege `permissions` at the top
of the file, `persist-credentials: false` on checkout, every action pinned by commit SHA,
`timeout-minutes` on each job, and values reaching a shell step through `env` instead of `${{ }}`
expansion (the same rule as the Tekton substitution above). Never check out pull-request code in
a `pull_request_target` job. Lint the workflow files in CI with `actionlint` and `zizmor`,
installed from checksum-verified releases rather than a third-party action. See GitHub's
[secure-use guide](https://docs.github.com/en/actions/reference/security/secure-use) and
zizmor's [audits](https://docs.zizmor.sh/audits/).

A Konflux tenant publisher (RHTAS carrier image plus the standard `ansible-galaxy`
publisher) or AAP's Zuul job are alternatives. For a tenant publisher, declare the
`release`, `releasePlan` and `snapshot` string inputs; the controller supplies
`namespace/name` references, unlike ITS `SNAPSHOT` JSON. A separate service
account in the build namespace does not isolate Hub credentials from workloads
that can select it or mount its secrets, so production use needs a managed or
otherwise isolated release service ([Konflux trust model](https://konflux-ci.dev/docs/trust-model/)).
Whichever path is chosen, rehearse on an isolated trial server or repository with
verified visibility and promotion settings. Hub's `staging` approval queue is not
isolated: auto-approval can promote its contents, and hosted Hub expects uploads
ready for approval (AAP-47430). `release_ah.yaml` hard-codes the production hosted
Hub URL, so rehearse through a wrapper that targets the trial server. The disposable
AAP proposed above for CORENET-7509 can be that server: the containerized
installer's `samples/inventory-growth` includes `[automationhub]`.

Serialize collection publication and record destination, FQCN, version, manifest
digest and import/approval status. Wait for successful import and any required
approval, then poll customer visibility with a bounded timeout; upload completion
alone is not enough. Assign recovery ownership for a failed importer/approval
service and rehearse a retry (AAP-93498/93724). Resume an existing version only when
its `MANIFEST.json` matches the tested digest; otherwise fail and use a new version.
Do not delete/re-upload to make a retry pass. Verify through the actual customer
endpoint before installation; version equality alone is insufficient.

Use the approved channel signing service and verify collection signatures with
the customer's trusted keyring, independently of any OCI carrier. For a server
supporting Ansible's signature protocol, require `+1` or the approved stricter count:
plain `1`/`all` accept an empty signature set, and `1` is ansible-core's default, so an
unsigned collection installs without complaint (read in 2.21.4's `verify_file_signatures`).
Canary unsigned, wrong-key and tampered content. Installing the extracted local tarball does not
exercise server-provided
signatures; signed readback must use the exact FQCN/version from the destination.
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

Declare controller-side Python/system dependencies in packaged files that
`ansible-builder` can discover; keep development dependencies separate. Collection
`meta/execution-environment.yml` references files relative to the collection root,
not the full EE-definition schema's inline lists. Run Builder introspection on the
installed tarball and fail on missing files/dependencies, even if the importer only
warns. Exercise the selected roles in the supported AAP EE, including localhost
filters, SDKs/CLI tools and writable paths used there. Use an approved existing EE
or a pinned test EE; a workstation install alone cannot establish that contract.
[Collection metadata](https://github.com/ansible/ansible-builder/blob/de19e3eb/docs/collection_metadata.rst).

An EVPN-owned Execution Environment is optional unless Product approves it as a
shipped artifact. If shipped, pin its base and builder images, generate its context
with a pinned `ansible-builder`, and validate the generated Containerfile with
the target cluster's current build pipeline. Do not assume a generated stage
name, a raw-tarball OCI workaround, an EC exception, or a particular catalog task
without a reviewed target-cluster precedent.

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
by default, over a `run_if_changed` list that must name every input. Back the choice with a check
that fails when a tracked path is neither matched by some lane's trigger nor declared
documentation-only.

### Tide and Konflux contexts

In the `openshift` org, Prow's tide merges. Its per-repository context options in
[`core-services/prow/02_config/_config.yaml`](https://github.com/openshift/release/blob/4069337512/core-services/prow/02_config/_config.yaml)
treat present non-Prow contexts, such as Konflux checks, as required unless the
repository sets `skip-unknown-contexts` or an optional `Red Hat Konflux.*` regex,
as some do. Tide waits for an absent context only if it is listed in
`required-contexts` ([tide policy](https://github.com/kubernetes-sigs/prow/blob/f21dfc5/pkg/config/tide.go)).
BGP Cloud Connector sets neither, and its branch protection requires two Prow
contexts, so a late Konflux check does not hold a merge. On its PRs the Konflux
GitHub App for the cluster reports builds as `Konflux kflux-prd-rh02 /
<component>-on-pull-request` and ITSs as `Red Hat Konflux / <scenario> /
<application>`, with optional ITSs `neutral`. List EVPN's blocking Konflux contexts
in `required-contexts` when onboarding the repository. Keep that list in one reviewed file and
compare it on a schedule with the ITS, Component and Prow job names the repositories can emit:
tide does not merge while a listed context is missing (a renamed scenario), and a blocking
context left off the list does not hold a merge while it is late. Verify the current SHA's
expected build/ITS set, including the interval before Konflux checks appear, after
a new commit and after a failed-then-successful retry.

The repository's onboarding [PR #86165](https://github.com/openshift/release/pull/86165)
(open; read at its 2026-10-05 revision, after the first skeleton of September 29) builds
`Dockerfile.root` as the build root, defines the `verify` test and generates one `always_run`
presubmit for it. Its `main` tide query requires `approved`, `lgtm`, `jira/valid-reference` and
`verified`, and sets no `required-contexts`, `skip-unknown-contexts` or `trusted_apps`. BGP Cloud Connector's query requires
only `approved` and `lgtm`. A Konflux nudge PR carries no Jira key in its title,
so it would need a human to add the reference and `/verified`; decide whether to
keep that query or to add the nudge author's exception described below.

### Who may run pipelines

Include a fork/external-contributor change, its approval and a subsequent commit
in that canary. Verify both authorization to execute and required status reporting
on the current SHA. A forge label or an earlier `/ok-to-test` is insufficient.
PaC runs a PR without approval when its author is an organization member, a
collaborator, has push access to branches in the repository or is listed in the default
branch's `OWNERS`; GitHub bot authors are not blocked either
([authorization rules](https://pipelinesascode.com/docs/guides/running-pipelines/)).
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

OpenShift CI has a precedent for protecting the harness. `app-sre/infra`'s `validate` and
`terraform-plan` tests mount credentials on pull-request runs. `validate` restores the Makefile
and scripts from the trusted base (`git checkout "${PULL_BASE_SHA}" -- Makefile hack/`);
`terraform-plan` runs its planner from `git show "${PULL_BASE_SHA}:…" | python3 -I -` (`-I` keeps
a pull-request-added `json.py` from shadowing the standard library), and that planner refuses
authors who are not organization members or collaborators
([configuration](https://github.com/openshift/release/blob/988805e8e926/ci-operator/config/app-sre/infra/app-sre-infra-main.yaml)).
That protects the tooling that drives privileged calls, not the code under test; code that must
run with the credential still needs the approval above.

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
runs can silently validate an older successful build. Include equal-timestamp
duplicates and a deleted pre-start run in this canary; Konflux's load-test probe
failed exactly that way until it selected by commit SHA (KONFLUX-16041).
Monitor `test.appstudio.openshift.io/create-snapshot-status` before runs are pruned.
A successful Tekton build or timestamp-based lookup is insufficient. After a
missing-Snapshot failure, restore capacity and explicitly reconstruct a candidate
from retained verified outputs or rebuild; do not assume pruning permits automatic
recovery. Run the same required qualification on the recovered candidate.
[Controller
handoff](https://github.com/konflux-ci/integration-service/blob/11cc455b/internal/controller/buildpipeline/buildpipeline_adapter.go).

### Generated PipelineRuns and resolvers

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
Tekton scope is `.tekton/`; extend file patterns and add supported custom managers
where needed. Its enabled `ansible-galaxy` and `github-actions` managers can also
propose collection-dependency and SHA-pinned workflow updates, including
`release_ah.yaml`. Show an update proposal and rebuild path for these inputs, or assign
manual update ownership and cadence. Include generated locks: where CI installs from a lock
compiled from a human-edited input (for example `pip-compile` output), show that the update
proposal regenerates the lock, because a bot change to the input alone leaves CI on the old
locked versions and the proposal inert. RHAI's AIPCC-31900/30134 show how configured automation
can still miss references. [Manager scope](https://konflux-ci.dev/docs/mintmaker/default-config/),
[supported references](https://docs.renovatebot.com/modules/manager/tekton/).
Exercise two consecutive digest updates.
Verify source-branch cleanup and new PR creation; reconcile a stranded bot branch
with its owner before deleting it. Monitor actual PipelineRun/PR creation, not just
webhook delivery (KFLUXSPRT-7906/9022).

Canary test-code resolution with a harmless PR-only Pipeline/Task marker and
verify the resolved SHA, including nested references. At `11cc455b` the integration
controller rewrote a git resolver to the PR's revision only when `url` matched the
source repository and `revision` matched the PR target branch; `org`/`repo` API mode
and explicitly pinned revisions got no rewrite. On `main` since September 27
(KONFLUX-15531) it also rewrites `serverURL`/`org`/`repo` resolvers that match the
component's repository and points fork PRs at the fork; pinned revisions still get none,
and the deployed version is unchecked. Keep cloud
credentials out of unapproved PR execution. Release qualification uses approved
immutable test revisions. [Tekton contract](https://tekton.dev/docs/pipelines/git-resolver/),
[controller
implementation](https://github.com/konflux-ci/integration-service/blob/11cc455b/tekton/integration_pipeline.go).

Exercise release-preflight evidence retrieval after live test PipelineRuns are
pruned, using the release identity and the target cluster's KubeArchive or export path.
Retain run UIDs, candidate digests and resolved test revisions. Canary two attempts
for one Snapshot/scenario: reconcile the accepted attempt with Snapshot status,
preserve both histories and prove cancellation cannot clean up the other run.
A visible historical UI entry does not prove that a release gate can read it.
Match retrieved Snapshot identity and component digests to the release record.
With their owners, prove retention/retrieval of managed and internal publisher
results/logs and required reports for every artifact. Canary a missing report and
a failed copy followed by a successful one; a green archive job can hide both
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

The first CI pull requests are complete when required source checks are green (or temporary
debt has an owner and expiry), the collection tarball installs from the built
artifact, and the privileged/cloud test boundary is explicit.
