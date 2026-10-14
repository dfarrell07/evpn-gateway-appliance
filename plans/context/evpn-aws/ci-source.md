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
| Gate | Prow runs `make verify OFFLINE=1`; `verify: check`. `check` runs `check-corpus` (`tools/check-all.sh`: planning links and anchors; revision pins only without `OFFLINE`), `check-public` (public-safety scan), `check-yaml` and `check-ansible` (collection lint, playbook syntax, build with tarball allowlist, clean install, Builder introspection and role discovery) |
| Runner | The merged [release config](https://github.com/openshift/release/blob/fbf3035dcf9869169a86a3658d74085119487570/ci-operator/config/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main.yaml) builds `ansible-test-runner` from the PR's `Dockerfile.ci`, overriding its base image, and reports required `ci/prow/images` and `ci/prow/verify` (since release#86670, 2026-10-13) |
| Tools | `Dockerfile.ci` pins ansible-core, ansible-lint, yamllint, ansible-builder and the four Galaxy dependencies, and installs Git from the base repositories. Local `make` builds and runs the same image; `USE_IMAGE=0` uses host tools. `Dockerfile.root` is unused (removed by #13); do not pin tools there |
| Open | Markdown lint [#15](https://github.com/openshift/evpn-gateway-appliance/pull/15) (draft), image sources [#6](https://github.com/openshift/evpn-gateway-appliance/pull/6) (predates #7 and needs a rebase), `Dockerfile.root` removal [#13](https://github.com/openshift/evpn-gateway-appliance/pull/13) |

Known limits of the current checks:

- `check-public-safe.py` skips missing inputs, files over 2,000,000 bytes, known binary
  suffixes and files with an early NUL byte, and skips every rule on a line carrying its
  inline approval marker. It reads the working tree, not history or commit messages.
- `check-pins.py` resolves hexadecimal revisions only; a link pinned to a tag is not checked.
  Cite tool and repository sources by commit SHA, with the release version in prose.
- Positive Prow runs exist for the current runner. A safe failing run that Tide refuses
  to merge has not been recorded; capture one the next time the runner or required
  contexts change.

## How to add a check

1. **One complete feature per PR:** the tool pin in `Dockerfile.ci`, native configuration,
   the Make target and the source fixes that make the tree pass. Prow builds the PR's own
   `Dockerfile.ci`, so the tool and its first use can land together. Pin PyPI tools in the
   existing `pip install`; for others use a lockfile (as #15 does for npm) or an exact
   release with its checksum.
2. **Wire it in `rules.mk`:** a `.PHONY` `check-<name>` target listed in `check`'s
   prerequisites. `rules.mk` already runs recipes under Bash with `pipefail`. Select inputs
   the way existing targets do:
   `git ls-files -z -c -o --exclude-standard -- '<pattern>' | xargs -0 -r <tool> --`.
3. **Use the tool's own configuration.** No wrapper scripts, baselines or per-tool Prow jobs.
   Prefer fixing source to adding exceptions; keep exceptions narrow and commented.
4. **Keep the merge gate offline.** Advisory databases, link liveness and latest-version
   checks belong in a scheduled lane ([what may block](ci-bootstrap-spec.md#what-may-block-a-pull-request)).
5. **Verify:** run `make check OFFLINE=1` on the clean tree, then with one seeded defect the
   check must reject, then clean again. Confirm the PR's `ci/prow/images` and
   `ci/prow/verify` passed on the final SHA. Draft PRs do not get presubmits
   automatically; comment `/test all` or mark the PR ready.

Add a separate Prow job only for a measured runtime, resource, privilege or scheduling
need; another short linter in the same job is not such a need.

## Queue

Each row is independent; take whichever has ready inputs.

| Check | Inputs | Notes |
| --- | --- | --- |
| Markdown: markdownlint-cli2 | All tracked `*.md` | [#15](https://github.com/openshift/evpn-gateway-appliance/pull/15); needs Node >=22 and a locked npm install |
| Python and shell: Ruff, ShellCheck | `plans/context/evpn-aws/tools/*`, `ansible/tools/*.sh` | Basic rule sets (Ruff `E4,E7,E9,F`); add product scripts to the same targets as they arrive |
| Dockerfile: hadolint | `Dockerfile.ci`, then the image Containerfiles after #6 | hadolint 2.12.0 on the 2026-10-14 file reports DL3007 (`:latest` base, overridden by Prow), DL3041 (unpinned dnf package), DL3059 (consecutive RUN) and SC2155 (`export` with command substitution). Product files must not inherit CI-file exceptions |
| Ansible lint findings | `ansible/` | Main runs the `production` profile, skips `var-naming[no-role-prefix]` and demotes `risky-shell-pipe`/`ignore-errors` to warnings. Fix the findings and shrink those lists; no new tool |
| Role-discovery smoke | `check-ansible-install` | Set `ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false` for `ansible-doc` so a collection on the Python path cannot satisfy the role count ([tool notes](#tool-notes)) |

Later work belongs to [later CI](ci-bootstrap-spec.md#later-sequence): a native image build
of #6's sources, and Molecule role scenarios (pin Molecule in `Dockerfile.ci`; start with one
role's controller-only negative cases, [test placement](ci-bootstrap-spec.md#test-placement)).
`ansible-test sanity` is the standard collection check for publication, but it installs its
test environments from the network, so it belongs in the destination-check lane (L4), not
the offline gate.

## Deferred

These replacements and additions were evaluated and are not scheduled. Revisit one only
for a demonstrated coverage need or maintenance saving.

- **Provider tokens and history.** Ask the repository owner to confirm GitHub secret
  scanning and push protection are enabled; on a public repository they cover provider
  tokens across history without a Prow lane.
- **Gitleaks in place of `check-public-safe.py`.** Gitleaks finds provider tokens the helper
  does not, but its default configuration excludes paths such as lockfiles and SVGs, and
  it has no email, IP or private-term rules. Porting those rules costs more than the
  100-line helper. Gitleaks as an additional provider-token check is a reasonable later
  proposal; `gitleaks dir` does not honor `.gitignore`, so feed it Git-selected files.
- **History and commit-message scanning in Prow.** Needs a chosen scanner; confirm with one
  run that the job's clone contains `PULL_BASE_SHA`, and never fall back to a shorter range.
- **lychee in place of `check-links.py`/`check-pins.py`.** `lychee --offline` over all tracked
  Markdown would also cover files the helper skips (it reads only `plans/context/evpn-aws/*.md`
  and `examples/README.md`, not `AGENTS.md` or `ansible/`). It cannot replace `check-pins.py`:
  with a token it confirms that a private repository exists, not that a path exists at a
  revision. Locally, lychee 0.24.2 also read `[`, `*` and `?` in input names as globs.
- **Codespell.** No demonstrated need beyond Markdown lint.
- **Image inventory validators.** #6 removed its custom inventory helpers (its README still
  mentions them); start with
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
  `FILES.json` against `MANIFEST.json`; `collection verify` does, which matters once an
  artifact moves between systems ([content integrity](ci-bootstrap-spec.md#collection-content-integrity)).
- **Role discovery.** `ANSIBLE_COLLECTIONS_PATH` replaces the default collection paths, but
  `ansible-doc` still scans `ansible_collections` on the Python path unless
  `ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false`. A wrong artifact can then borrow the expected
  roles from an installed copy ([measured](ci-bootstrap-spec.md#measured-collection-build-and-import-behavior)).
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

Add a row here when a PR adds custom glue, with the reason.
