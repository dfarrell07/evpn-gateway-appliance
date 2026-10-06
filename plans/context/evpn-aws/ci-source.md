# Source CI: the first pull requests

Read this to add a CI check to this repository. It lists the changes in the order to make them,
one small pull request each, with the tool, the proof and what blocks it. Everything else about CI
is in [`ci-bootstrap-spec.md`](ci-bootstrap-spec.md), which a first step does not need.

Status on 2026-10-06. Measurements below were run that day on the merged tree, on the open pull
requests [#3](https://github.com/openshift/evpn-gateway-appliance/pull/3) (collection) and
[#6](https://github.com/openshift/evpn-gateway-appliance/pull/6) (image sources), and in the public
`registry.access.redhat.com/ubi9/python-312` image, a stand-in for the CI build root, which needs
credentials. "Not run" marks what only the real Prow job can show.

## Where things stand

| Piece | State |
| --- | --- |
| `make check` / `make verify` | Merged ([#4](https://github.com/openshift/evpn-gateway-appliance/pull/4)). Runs the Python checkers in `plans/context/evpn-aws/tools/` (links and anchors, pinned-revision resolution, plan snippets) and the public-safety scan of tracked files. `OFFLINE=1` skips the network checks; `TERMS=path` screens for names from a private list |
| `Dockerfile.root` | Merged ([#5](https://github.com/openshift/evpn-gateway-appliance/pull/5)). UBI 9 Python 3.12 base with `ansible-core` 2.21.4, `ansible-lint` 26.8.0 and `yamllint` 1.38.0 pinned. No `gitleaks`, `lychee`, `jq` or `gh` |
| Prow onboarding | [openshift/release#86165](https://github.com/openshift/release/pull/86165), open. Its `ci-operator` config builds `Dockerfile.root` as the build root and defines one test, `verify`, running `make verify OFFLINE=1` from `src`. The generated presubmit is `always_run` with no path filter, and the `main` tide query requires `approved`, `lgtm`, `jira/valid-reference` and `verified` and lists no required contexts |
| Collection, [#3](https://github.com/openshift/evpn-gateway-appliance/pull/3) | Open. Its workflow is staged and off; the maintainers asked for logic in Make targets or scripts and for Prow, not Actions |
| Bootc image sources, [#6](https://github.com/openshift/evpn-gateway-appliance/pull/6) | Open. Adds two more Python scripts under `image/tools/` |

In the UBI 9 Python image, `make check OFFLINE=1` passes in under a second, because `git`, `make`
and `python3` are present. Without `jq` the Snapshot snippet tests skip with a message instead of
failing. Git refuses a repository owned by another user ("dubious ownership"); whether the Prow
clone is owned by the job's user is not run, so the first pull request in the sequence checks it.

## What makes a CI pull request clearly correct

1. **One check or one tool swap.** The pull request says in its first line which check it adds and
   which file holds its logic.
2. **Logic in a Make target.** A job's command is `make <target>`; no test logic goes in
   `openshift/release` or in a workflow, so a developer runs exactly what CI runs.
3. **The tool lands before the check that uses it.** Pin the tool in `Dockerfile.root`, by version
   for a package and by digest for an image, in a pull request of its own. ci-operator builds the
   build root from `Dockerfile.root` at the base branch's HEAD, "even if `ci-operator` runs in the
   context of a PR that updates that `Dockerfile`" ([CI operator
   docs](https://docs.ci.openshift.org/docs/architecture/ci-operator/)), so a pull request cannot
   test its own image change in Prow, and a pull request that adds a tool and also calls it fails
   there. Prove the image change locally (see the [proof recipe](#proof-recipe)); the next pull
   request, which uses the tool, is the proof in Prow. A broken build root turns every job red, so
   keep a tool pull request to `Dockerfile.root` and a revert one commit.
4. **Green on arrival.** Run the check on the tree it will guard. A finding that cannot be fixed in
   the same pull request becomes dated debt with an owner in the tool's own configuration; if the
   fix belongs in another open pull request, wait for it, because a check that fails on merge gets
   switched off.
5. **Show it fail.** Give one seeded failing input and one passing input for the check, run in the
   build-root image (see the [proof recipe](#proof-recipe)). Never push a fake credential to the
   public repository to prove a scanner; an email address in the reserved `example.com`
   domain trips the email rule safely.
6. **Fail closed.** A missing tool or an unresolvable range is a failure, never a skip, and a check
   that finds nothing to scan where something must exist (an empty tarball) fails too.
7. **The merge gate needs no network.** Checks that move without a commit (external links,
   advisories, newest versions) run on a schedule, not in `verify`.
8. **Prow is the gate.** Use no `run_if_changed` or `skip_if_only_changed` filter: this repository
   is mostly Markdown, and a filter that exempts it would skip the job that guards it. GitHub
   Actions is optional and off by default in the `openshift` organization.
9. **Custom code needs a reason.** Prefer a maintained tool, pinned, plus configuration. The
   [custom-code budget](#custom-code-budget) lists what exists and when it goes.

## Where a check runs

A new check is a Make target that `make verify` depends on. The existing Prow test `verify` then
runs it with no change in `openshift/release`, and the required context stays `ci/prow/verify`.
Add `MAKEFLAGS += --keep-going` so one run reports every failing check (measured: a seeded address
and a broken link were both reported in one run).

Add a separate Prow test only when the environment differs: a container build, privileged or
nested virtualization, credentials, a cluster, or a runtime long enough to slow every pull request.
It is one `tests:` entry running `make <target>` in a pull request to `openshift/release`, so keep
it for a check that cannot live in `verify`.

## The sequence

Rows are ordered by risk removed per unit of effort, then by what blocks them. A step marked
"green" passes on today's tree. A step marked "red" fails today for the reason given, which another
pull request must fix first. A step lettered "a" puts a tool in the build root and changes nothing
else.

| Step | Pull request | Adds | Tool | State today | Blocked by |
| --- | --- | --- | --- | --- | --- |
| 0 | `openshift/release#86165` | The required `verify` test over today's checks | existing Python checkers | green; clone ownership, `PULL_BASE_SHA` and `verified` not run | Review by `openshift/release` owners |
| 1a | here | `gitleaks` in the build root | `Dockerfile.root` only | builds and runs in a UBI 9 image | Step 0 |
| 1 | here | Scan tracked files with `gitleaks`; delete `check-public-safe.py` | `gitleaks` 8.30.1 | green (parity gaps below) | Step 1a |
| 2 | here | Scan the pull request's commits and their messages | `gitleaks git` and `stdin` | green | Step 1; `PULL_BASE_SHA` in the clone |
| 3a | here | `lychee` in the build root | `Dockerfile.root` only | builds and runs in a UBI 9 image | Step 0 |
| 3 | here | Check relative links and anchors; delete `check-links.py` and `check-pins.py` | `lychee` 0.24.2 | green | Step 3a |
| 4 | here | Delete the remaining Python helpers and `make check`'s dependence on them | `acli` for Jira status | green | Steps 1 and 3 |
| 5a | here | `codespell`, `rumdl` and ShellCheck in the build root | `Dockerfile.root` only | installs from PyPI | Step 0 |
| 5 | here | Spelling of the plans | `codespell` | 1 finding | Step 5a |
| 6 | here | Markdown rules for the plans | `rumdl` | 8 findings | Step 5a |
| 7 | here | YAML lint of every tracked YAML file | `yamllint` (already in the build root) | green with warnings | Step 0 |
| 8 | here | Shell lint of tracked scripts | ShellCheck | green | Step 5a |
| 9 | here, after #3 | `ansible-lint` on `ansible/` | `ansible-lint` (already in the build root) | red: 32 failures | #3 fixed |
| 10 | here, after #3 | Syntax check of the five playbooks | `ansible-playbook --syntax-check` | red: 2 of 5 fail | #3 fixed |
| 11 | here, after #3 | Build the tarball and assert its file list | `ansible-galaxy`, #3's script | red: ships `inventory/` | #3 fixed |
| 12a | here, after #3 | The collection's declared dependencies in the build root | `Dockerfile.root` only | installs from Galaxy | #3 merged |
| 12 | here, after #11 | Install the built tarball in an empty path and find its roles | `ansible-galaxy`, `ansible-doc` | green once built | Steps 11 and 12a |
| 13a | here, after #6 | `hadolint` in the build root | `Dockerfile.root` only | installs from PyPI | #6 merged |
| 13 | here, after #6 | Lint the Containerfiles | `hadolint` 2.15.1 | 2 warnings per file | #6 pins its base; step 13a |
| 14 | here, after #6 | Check the image inventory | #6's own script | red: 11 failures | A decision on that script |

Tide requires a valid Jira key at the start of each title. Use the story whose acceptance
criteria the step serves: [CORENET-7622](https://redhat.atlassian.net/browse/CORENET-7622) (Prow
onboarding) for step 0 and the build-root and hygiene steps if its owner agrees,
[CORENET-7507](https://redhat.atlassian.net/browse/CORENET-7507) (collection CI) for steps 9 to 12
and [CORENET-7506](https://redhat.atlassian.net/browse/CORENET-7506) (appliance CI) for steps 13
and 14. Ask the story's owner when unsure; the plans assign no ownership.

What can start today, in parallel, because none depends on the others: the review comment on #3
(steps 9 to 12), the three build-root pull requests 1a, 3a and 5a, which change no check, and step
7, which needs no new tool. Each of steps 1, 3, 5, 6 and 8 follows its build-root pull request.

Steps 5 to 8 are independent of each other. Do not start step 2 before the first Prow run shows the
pull request's base commit is reachable ([step 2](#step-2--scan-commits-and-commit-messages)).

Not first steps: a Prow `images` test that builds the bootc image (needs the product import and a
tenant), Molecule, `antsibull-nox`, the simulated topology, Konflux pipelines, and every candidate
gate. They are in [`ci-bootstrap-spec.md`](ci-bootstrap-spec.md) and the
[pipeline plan](pipeline-spec.md#3-integration-gates-and-test-infrastructure), and each needs
inputs that do not exist yet.

## Step specifications

### Step 0 — the `verify` test

[openshift/release#86165](https://github.com/openshift/release/pull/86165) already defines it. The
review there should confirm, before it merges:

- the build root builds from `Dockerfile.root` (at the base branch's HEAD, so a later change to that
  file is tested only after it merges) and the job's clone can run `git` (the ownership error
  above), because `make check` calls `git ls-files`; `/pj-rehearse` runs the job before the
  configuration merges;
- the test sets no `optional`, so tide waits for it, and the presubmit has no path filter;
- the base commit is reachable (needed from step 2): print `git rev-parse "$PULL_BASE_SHA"` in a
  rehearsal.

Done when the rehearsal is green, and then on this repository: a docs-only pull request runs and
passes `ci/prow/verify`, and a draft pull request that adds an `example.com` email address to a
plan fails it (close it unmerged).

### Step 1 — scan tracked files with `gitleaks`

**1a, the build root.** `Dockerfile.root` gains a first stage and a copy, and nothing else changes:

```dockerfile
FROM ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f AS gitleaks
# ... existing FROM and RUN lines ...
COPY --from=gitleaks /usr/bin/gitleaks /usr/local/bin/gitleaks
```

The binary is statically linked and runs as a non-root user. Proof: build it and run
`gitleaks version` in the [proof recipe](#proof-recipe)'s image (done on 2026-10-06 with the public
UBI 9 Python base, which printed `v8.30.1`).

**1, the check.** Replaces `check-public-safe.py`, in one pull request:

- `.gitleaks.toml` extends the default rules and adds six declarative rules for what the Python
  scanner found: email addresses, IPv4 addresses outside documentation, loopback and private ranges,
  12-digit account IDs, SSH public keys, internal chat and document links, and support-case numbers.
  Accept a known false positive with `gitleaks:allow` on the line (no kept file carries the old
  `public-safe: ok` annotation, so nothing converts). The private ranges allowed are those
  `--allow-private` allowed: without them #3 produces 46 findings, every one a private address.
- The `secrets` target is `gitleaks dir . --redact --no-banner`; `TERMS` stays, as a `grep -F -f`
  over tracked files, failing closed when the terms file is unreadable.
- `check-public-safe.py` is deleted in the same pull request, with its call in `check-all.sh` and
  the `Makefile`: it flags its own `1.2.3.400` comment under the new rules.

Proof, run in the build-root image: the tree passes; a seeded email, public address, 12-digit
account ID, internal link and support-case number each fail with the value redacted;
a private address and a `gitleaks:allow` line pass; and on #3's tree the only findings are two
account IDs that are public AMI owners, which the Python scanner also reported.

Parity gaps to accept in the pull request description, or close with one declarative rule each:
`gitleaks` filters by entropy, so a low-entropy `password = <word>` assignment and a hand-typed
example token are not reported while random-looking credentials are; and an `AKIA…EXAMPLE` key is
deliberately ignored. GitHub secret scanning and push protection cover provider tokens at push time
and need a repository owner to enable them.

### Step 2 — scan commits and commit messages

Adds the history scan the Python scanner never had. In the `secrets` target, after the tree scan:

```make
RANGE ?= $(or $(PULL_BASE_SHA),origin/main)..HEAD
	@git rev-list --count $(RANGE) >/dev/null || { echo "RANGE $(RANGE) does not resolve" >&2; exit 1; }
	gitleaks git . --redact --no-banner --log-opts "$(RANGE)"
	git log --format=%B $(RANGE) | grep -viE '^(signed-off-by|co-authored-by):' | gitleaks stdin --redact --no-banner
```

`gitleaks` exits 0 on a range it cannot resolve and never reads commit messages, so the second line
and the third are part of the check, not decoration. Sign-off trailers carry addresses by design.

Proof: a token added in one commit and removed in the next fails; an address in a commit message
fails; a trailer alone passes; an unresolvable range fails. Run on 2026-10-06 against scratch
repositories with `gitleaks` 8.30.1, all as listed. In Prow the range must resolve, so this step
waits on the step 0 rehearsal; if the clone lacks the base commit, make the job fetch it rather than
fall back to a shorter range, which would quietly shrink the scan.

### Step 3 — check links with `lychee`

**3a, the build root.** The same shape as 1a, with
`docker.io/lycheeverse/lychee:0.24.2-alpine@sha256:2255c0b916cc8fc4193f59a4549358a6bae0f7d4ea16b5e1dd4c3b2733c35504`
copied from `/usr/local/bin/lychee`. Use that image's binary, which is statically linked, and not
the glibc release binary, which needs glibc 2.39 where UBI 9 has 2.34. Proof: `lychee --version` in
the build image (done on 2026-10-06: `lychee 0.24.2`).

**3, the check.** Replaces `check-links.py` and `check-pins.py`, and removes their calls from
`check-all.sh`. `lychee.toml` (the dotted `.lychee.toml` name is ignored silently) sets
`include_fragments = "anchor-only"` and excludes Jira and internal GitLab hosts, which need
authentication. `links` is `lychee --offline plans AGENTS.md` and fails on any error;
`links-online`, which also fetches external URLs and the pinned GitHub revisions, is not part of
`verify` and belongs in a scheduled job.

Proof: the tree reports no errors (1,045 links in 10 ms, 740 external ones excluded offline); a
seeded broken anchor and a missing file are both reported.

### Step 4 — retire the Python helpers

Removes `plans/context/evpn-aws/tools/`. `jira-status.py` becomes the `jira-status` target over
`acli`. `test-snippets.py` tests two snippets in the plans; once #3's
`tools/check-collection-tarball.sh` is the tarball check, the plan links to that script, and the
Snapshot `jq` sketch is labelled untested until its gate exists. Nothing in this step adds a check,
so it needs only a clean `make verify`.

### Steps 5 to 8 — documentation and shell hygiene

**5a, the build root.** One pull request pins `codespell`, `rumdl` and `shellcheck-py` (a wheel that
bundles ShellCheck 0.11.0) in the existing `pip install` line. Proof: each prints its version in the
build image. After that, each step is one configuration file and one Make target, and passes on its
own pull request once the findings are fixed there.

- **5, `codespell`.** One finding today: `unparseable` in `pipeline-spec.md`.
- **6, `rumdl`** with line length (`MD013`) off, because the plans wrap prose at 100 columns and
  leave tables unwrapped. Eight findings: four bold lines used as headings, three lines that begin
  with `#` because a link wrapped before an issue number, and one list spacing.
- **7, `yamllint`** (already in the image) over every tracked YAML file, with a relaxed 120-column
  configuration. Green: two long-line warnings in `examples/`, which `yamllint` does not fail on.
- **8, ShellCheck** over tracked `*.sh`. Green: the one script in #3 is clean. The target lists
  tracked `*.sh` files and passes when there are none, since an empty list means nothing to lint,
  not a missing input.

### Steps 9 to 12 — the collection

Measured on #3's head on 2026-10-06 with the versions `Dockerfile.root` pins. These steps wait for
#3 to pass its own checks, so the first action is a review comment on #3 with these results.

| Check | Result on #3 | What #3 must change |
| --- | --- | --- |
| `yamllint -c .yamllint .` | passes, two warnings | nothing |
| `ansible-lint` (its own `.ansible-lint`, `production` profile) | 32 failures, 20 warnings (12 `risky-shell-pipe`, 8 `ignore-errors`, both kept as warnings) | A YAML parse error at `roles/evpn_onprem_appliance/meta/argument_specs.yml:8` (the role's description list), ten long lines and six brace spacings, seven task-name findings, four non-canonical module names, one missing `changed_when` |
| `ansible-playbook --syntax-check` on the five playbooks | `deploy.yml` and `health-check.yml` fail on the same parse error | The same fix |
| Build, then assert the tarball's file list with #3's script | The script fails: the tarball ships `inventory/hosts.yml.j2` and `inventory/group_vars/all.yml`, so `build_ignore: inventory/` does not exclude them | A `build_ignore` that does (the allowlist script is the control that caught it) |
| Install into an empty path | Installs; `ansible-doc -t role -l` finds the roles; `ansible.utils` is pulled from Galaxy | Pin the dependencies in the image so the gate needs no network |
| Collection name | `redhat.evpn_gateway_appliance` in `galaxy.yml` | `network.evpn_gateway`, [decided](kickoff-decisions.md#already-settled) in review on 2026-10-02 |

Running `ansible-lint` or `ansible-playbook` inside `ansible/` creates `.ansible/`, and the tarball
build then ships it. The check builds from a clean export (`git archive`) or from a temporary
copy, and `build_ignore` lists `.ansible`.

The four targets, once #3 is green, one pull request each:

- `lint-ansible` (step 9): from `ansible/`, `yamllint -c .yamllint .`, then `ansible-lint -c
  .ansible-lint roles playbooks`. Dated debt goes in `.ansible-lint`'s `skip_list` with the expiry
  in a comment (#3 already skips `var-naming[no-role-prefix]`, 83 of the 113 findings the prototype
  had).
- `syntax-ansible` (step 10): `ansible-playbook --syntax-check` on each playbook. It does not prove
  the dependency list, because `include_tasks` files are not parsed
  ([why](ci-bootstrap-spec.md#required-source-checks)).
- `build-collection` (step 11): export, `ansible-galaxy collection build`, then
  `tools/check-collection-tarball.sh`, which prints the `MANIFEST.json` digest to record. No tool
  compares a tarball to an approved list, so this script is the one piece of custom logic the
  collection needs.
- `install-collection` (step 12): `ansible-galaxy collection install --no-deps` of the built tarball
  into a temporary path, then `ansible-doc -t role -l` must list every shipped role. Step 12a comes
  first: `Dockerfile.root` installs the collection's declared dependencies from a pinned
  `requirements.yml`, so the gate needs no network. Proof for 12a: the install runs in the
  [proof recipe](#proof-recipe)'s image with the network off after the build.

Molecule, `ansible-test sanity`, the importer and publication come later
([collection and EE artifacts](ci-bootstrap-spec.md#collection-and-ee-artifacts)); none removes a
risk that these four leave open.

### Steps 13 and 14 — the bootc image sources

Measured on #6's head on 2026-10-06.

- **`hadolint` 2.15.1** (step 13; step 13a pins the `hadolint-py` wheel, which bundles the binary,
  in the build root first): each Containerfile has
  two warnings, `DL3006` (a `FROM` without a tag) and `DL3041` (RPM versions not pinned in `dnf
  install`), and `DL3059` information about consecutive `RUN`s. A `.hadolint.yaml` that ignores
  `DL3041` and `DL3059`, with the reason that RPM versions come from a lock file and layers are not
  a goal, leaves `DL3006`, which #6 fixes by pinning the base by digest. `bootc container lint`
  needs a built image and belongs with the build.
- **`check-image-inventory.py` and `resolve-payload-digests.py`** (213 lines of Python in #6) fail
  today with 11 findings: unpinned digests, `:latest` and community images in the `rhel9`
  Containerfile that the README says is out of scope. Do not wire the script into CI until it
  passes. Whether a custom inventory is needed at all, or a digest-updating bot
  ([MintMaker](https://konflux-ci.dev/docs/mintmaker/default-config/)) and `hadolint` do the job,
  is a question for #6's review and goes in the [budget](#custom-code-budget).

## Proof recipe

Run a step's check in the image CI uses, so a missing tool shows up before the pull request does.
The CI registry needs credentials; substitute the public base for a local run:

```bash
sed 's#^FROM registry.ci.openshift.org/ocp/ubi-python-312:9#FROM registry.access.redhat.com/ubi9/python-312#' \
  Dockerfile.root > /tmp/Dockerfile.local
podman build -f /tmp/Dockerfile.local -t ega-ci .
podman run --rm -u 1234:0 -v "$PWD:/src:ro,Z" ega-ci bash -c \
  'cp -r /src /tmp/w && cd /tmp/w && make verify OFFLINE=1'
```

Seed the failing input in a scratch copy, never in a branch you will push. Record the passing and
failing runs in the pull request description. Unprivileged users and a read-only source mirror
what the job does.

## Custom-code budget

Every program this repository carries, and when it goes.

| Code | Lines | Does | Replaced by | When |
| --- | --- | --- | --- | --- |
| `tools/check-public-safe.py` | 100 | Public-safety scan of tracked files | `gitleaks` and `.gitleaks.toml` | Step 1 |
| `tools/check-links.py`, `check-pins.py` | 156 | Link, anchor and pinned-revision checks | `lychee` | Step 3 |
| `tools/jira-status.py` | 66 | Status of every cited Jira key | `acli` in a Make target | Step 4 |
| `tools/test-snippets.py`, `check-all.sh` | 133 | Tests the plans' snippets | Nothing; the snippets move into scripts or are marked untested | Step 4 |
| `ansible/tools/check-collection-tarball.sh` (#3) | 26 | Fails a tarball with a path nobody approved | Nothing found: `build_ignore` is a deny list, and the importer accepts stray files | Stays |
| `image/tools/*.py` (#6) | 213 | Image inventory and digest resolution | Decide in #6's review | Open |
| Konflux test-result and Snapshot checks | — | Fail-closed qualification | Not first steps; see [audit rows 7, 8 and 18](ci-bootstrap-spec.md#custom-logic-audit) | Later |
