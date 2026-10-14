# Source CI: the next pull requests

This proposal covers the static checks that run in the existing Prow `verify` job: what
runs today, how to add a check, and what comes next. Jira criteria and
[recorded decisions](kickoff-decisions.md) govern scope. Product builds, role tests and
release lanes are [later CI](ci-bootstrap-spec.md#later-sequence).

## Where things stand

Rechecked on 2026-10-14 against main `31cfdbb9`, after collection
[#7](https://github.com/openshift/evpn-gateway-appliance/pull/7) merged.

| Piece | State |
| --- | --- |
| Gate | Prow runs `make verify OFFLINE=1`; `verify: check`. `check` runs `check-corpus` (planning links/pins via `tools/check-all.sh`), `check-public` (public-safety scan), `check-yaml` and `check-ansible` (collection lint, playbook syntax, build with tarball allowlist, clean install, Builder introspection and role discovery) |
| Runner | The merged [release config](https://github.com/openshift/release/blob/fbf3035dcf9869169a86a3658d74085119487570/ci-operator/config/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main.yaml) builds `ansible-test-runner` from the PR's `Dockerfile.ci`, overriding its base image, and reports required `ci/prow/images` and `ci/prow/verify` |
| Tools | `Dockerfile.ci` pins ansible-core, ansible-lint, yamllint, ansible-builder and the four Galaxy dependencies, and installs Git from the base repositories. Local `make` builds and runs the same image; `USE_IMAGE=0` uses host tools |
| Open | Markdown lint [#15](https://github.com/openshift/evpn-gateway-appliance/pull/15) (draft), image sources [#6](https://github.com/openshift/evpn-gateway-appliance/pull/6), `Dockerfile.root` removal [#13](https://github.com/openshift/evpn-gateway-appliance/pull/13) |

Known limits of the current checks:

- `check-public-safe.py` skips missing inputs, files over 2,000,000 bytes, known binary
  suffixes and files with an early NUL byte, and skips every rule on a line marked
  `public-safe: ok`. It reads the working tree, not history or commit messages.
- `check-pins.py` resolves hexadecimal revisions only; a link pinned to a tag is not checked.
  Cite tool and repository sources by commit SHA, with the release version in prose.
- Positive Prow runs exist for the current runner. A safe failing run that Tide refuses
  to merge has not been recorded; capture one the next time the runner or required
  contexts change.

## How to add a check

1. **One complete feature per PR:** the tool pin in `Dockerfile.ci`, native configuration,
   the Make target and the source fixes that make the tree pass. Prow builds the PR's own
   `Dockerfile.ci`, so the tool and its first use can land together.
2. **Wire it in `rules.mk`:** a `.PHONY` `check-<name>` target listed in `check`'s
   prerequisites. `rules.mk` already runs recipes under Bash with `pipefail`. Select inputs
   the way existing targets do:
   `git ls-files -z -c -o --exclude-standard -- '<pattern>' | xargs -0 -r <tool> --`.
3. **Use the tool's own configuration.** No wrapper scripts, baselines or per-tool Prow jobs.
   Prefer fixing source to adding exceptions; keep exceptions narrow and commented.
4. **Keep the merge gate offline.** Advisory databases, link liveness and latest-version
   checks belong in a scheduled lane ([what may block](ci-bootstrap-spec.md#what-may-block-a-pull-request)).
5. **Verify:** run `make check OFFLINE=1` on the clean tree, then with one seeded defect the
   check must reject, then clean again. Record the PR's `ci/prow/images` and
   `ci/prow/verify` results for the final SHA. Draft PRs do not get presubmits
   automatically; comment `/test all` or mark the PR ready.

Add a separate Prow job only for a measured runtime, resource, privilege or scheduling
need. The historical verify run took 7 min 23 s, mostly preparing source, so another
short linter is not such a need.

## Queue

Each row is independent; take whichever has ready inputs.

| Check | Inputs | Notes |
| --- | --- | --- |
| Markdown: markdownlint-cli2 | All tracked `*.md` | [#15](https://github.com/openshift/evpn-gateway-appliance/pull/15); needs Node >=22 and a locked npm install |
| Python and shell: Ruff, ShellCheck | `plans/context/evpn-aws/tools/*`, `ansible/tools/*.sh` | Basic rule sets (Ruff `E4,E7,E9,F`); add product scripts to the same targets as they arrive |
| Dockerfile: hadolint | `Dockerfile.ci`, then the image Containerfiles after #6 | hadolint 2.12.0 on the 2026-10-14 file reports DL3007 (`:latest` base, overridden by Prow), DL3041 (unpinned dnf package), DL3059 (consecutive RUN) and SC2155 (`export` with command substitution). Product files must not inherit CI-file exceptions |
| Ansible lint findings | `ansible/` | Main runs the `production` profile, skips `var-naming[no-role-prefix]` and demotes `risky-shell-pipe`/`ignore-errors` to warnings. Fix the findings and shrink those lists; no new tool |
| Collection artifact | `ansible/` build | `check-ansible` already builds, allowlists and installs the tarball. Add native `ansible-galaxy collection verify --offline` if content integrity is needed before release work |

Later work belongs to [later CI](ci-bootstrap-spec.md#later-sequence): a native image build
of #6's sources, then one Molecule scenario per role.

## Deferred

These replacements and additions were evaluated and are not scheduled. Revisit one only
for a demonstrated coverage need or maintenance saving.

- **Gitleaks in place of `check-public-safe.py`.** Gitleaks finds provider tokens the helper
  does not, but its default configuration excludes paths such as lockfiles and SVGs, and
  it has no email, IP or private-term rules. Porting those rules costs more than the
  100-line helper. Gitleaks as an additional provider-token check is a reasonable later
  proposal; `gitleaks dir` does not honor `.gitignore`, so feed it Git-selected files.
- **History and commit-message scanning.** Needs a chosen scanner and proof that the Prow
  clone contains `PULL_BASE_SHA`; never fall back to a shorter range.
- **lychee in place of `check-links.py`/`check-pins.py`.** lychee 0.24.2 treats `[`, `*`
  and `?` in a filename as a glob: a tracked `proof[1].md` with a broken anchor passed
  with zero links checked. With a token it confirms that a private repository exists, not
  that a path exists at a revision.
- **Codespell.** No demonstrated need beyond Markdown lint.
- **Image inventory validators.** #6 removed its custom inventory helpers; start with
  hadolint, ShellCheck and a native build.

## Tool notes

Facts that cost time to rediscover:

- **Runner.** Prow overrides `Dockerfile.ci`'s `FROM`, so a local image can differ from
  Prow's. In a linked Git worktree the image's copied `.git` points outside the build
  context; use `USE_IMAGE=0` there.
- **yamllint.** `key-duplicates` compares scalar text, so `true`/`True` or `01`/`1` as
  duplicate keys pass although the YAML loader merges them.
- **markdownlint-cli2.** Arguments are globs; prefix a filename with `:` to make it literal.
  `npm ci` against the lockfile pins transitive packages; a global version pin does not.
- **ShellCheck** does not see shell embedded in Dockerfiles or Tekton; hadolint covers
  Dockerfile `RUN` lines.
- **Collection build.** `build_ignore` is a deny list without negation, so new files ship
  by default; `ansible/tools/check-collection-tarball.sh` allowlists the tarball. The
  builder's `manifest` directive (needs `distlib`) is the native alternative.
  `ansible-galaxy collection install` checks payloads against `FILES.json` but not
  `FILES.json` against `MANIFEST.json`; `collection verify --offline` does.
- **Role discovery.** `ansible-doc` also finds collections on the Python path and default
  collection paths. The smoke is meaningful only while the image itself does not install
  `network.evpn_gateway`.
- **Ansible lint.** Lint and syntax checks do not run role argument validation; runtime
  negative cases do ([test placement](ci-bootstrap-spec.md#test-placement)).

## Custom-code budget

Custom CI code needs a requirement that no maintained tool covers. Current code:

| Code | Lines | Keep until |
| --- | --- | --- |
| `plans/context/evpn-aws/tools/check-public-safe.py` | 100 | A native scanner covers its email, address, account and private-term rules |
| `plans/context/evpn-aws/tools/check-links.py`, `check-pins.py` | 111 + 45 | A native link checker handles literal filenames and authenticated revision paths |
| `plans/context/evpn-aws/tools/check-all.sh` | 15 | The helpers above are retired |
| `ansible/tools/check-collection-tarball.sh` | 26 | The native `manifest` directive plus required-path checks replace it |

[#14](https://github.com/openshift/evpn-gateway-appliance/pull/14) retired `jira-status.py` and `test-snippets.py` (206 lines); use the read-only
[Jira commands](context.md#refreshing-requirements-with-read-only-jira-commands) instead.
Add a row here when a PR adds custom glue, with the reason.
