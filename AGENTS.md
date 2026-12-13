# Agent instructions

EVPN Gateway Appliance (EGA) connects OpenShift EVPN to AWS through a bootc image, disk
images, an AMI and an Ansible collection. This public repository holds the collection
(`ansible/`, see its README), CI entry points and the delivery plans
(`plans/context/evpn-aws/`). Check the tree before assuming other product source exists.

## Working here

- For plan, CI or collection changes, use the reading map in
  `plans/context/evpn-aws/agent-guide.md` to choose which plans to open. Before fixing
  something `source-audit.md` records, read that row: some fixes depend on an open decision.
- Jira acceptance criteria are the requirements. A decision exists only when
  `plans/context/evpn-aws/kickoff-decisions.md` records an accountable owner, date and
  evidence (owners in its table are proposed). Other plan content is a proposal or dated
  evidence to recheck; merged code is current state.
- Keep plan file names, decision numbers and headings or audit-row titles that source comments
  cite stable; if a rename is needed, `git grep` and update every reference.
- Sign off every commit for the DCO (`git commit -s`).
- Start PR titles with a Jira key (`CORENET-1234: ...`) or `NO-JIRA:` for untracked changes;
  Tide needs one. Ask if unsure. Draft PRs get no CI until marked ready or someone comments
  `/test all`.

## Verify

```bash
make check OFFLINE=1              # Prow's gate (make verify OFFLINE=1); Prow swaps the image base
make check OFFLINE=1 TERMS=path   # also screens names listed in a private file outside the repo
make check USE_IMAGE=0            # no OFFLINE: online link/pin/Galaxy checks; needs host gh auth
```

Run the first before committing and before pushing. `USE_IMAGE=0` uses host tools, so results
can differ from Prow. In a linked Git worktree the image path fails (its copied `.git` points
outside the build context); run `make check OFFLINE=1 USE_IMAGE=0` there, or clone the worktree
into a plain directory for the image path. Checks in several checkouts at once share the default
image tag and can rebuild it under each other; pass `CI_IMAGE=localhost/<name>:<tag>` per
checkout. The image copies the tree and runs as UID 1001, so a checkout made under umask 077
fails with `Permission denied`; clone with umask 022. If a test fails with `Local RPC server did
not start`, rerun once and investigate only if it recurs.

## Labels and commands

Prow and Tide settings live in `openshift/release`, under
`core-services/prow/02_config/openshift/evpn-gateway-appliance/` and
`ci-operator/config/openshift/evpn-gateway-appliance/`. Tide merges a PR to `main` once it has
`lgtm`, `approved`, `verified` and `jira/valid-reference`, none of `do-not-merge/hold`,
`do-not-merge/work-in-progress`, `do-not-merge/invalid-owners-file`, `jira/invalid-bug` or
`backports/unvalidated-commits`, and its required jobs pass (`verify` and `images` always; `e2e`
and `molecule` unless only plans, Markdown, `LICENSE` or `OWNERS` changed). It also needs a clean
merge: `needs-rebase` marks a conflict. Release branches do not need `verified`.

- `jira/valid-reference` comes from the PR title (see above).
- `approved` comes from `/approve` by an `OWNERS` approver; an author who is an approver gets it
  on their own PR. `/lgtm` does not add it, and pushes keep it.
- `lgtm` comes from `/lgtm` or an approving review by a repository collaborator other than the
  author (`/lgtm cancel` removes it). Every push removes it, so batch fixes to a PR that has it
  into one push.
- `verified` comes from a collaborator, the author included, commenting `/verified by <how>`; this
  repo uses `/verified by CI`, posted by hand once CI passes. Every push removes it, so post it
  again once CI passes on the new head. It is cheap to restore, so it is no reason to hold back
  a fix.
- `/hold` and `/hold cancel` (anyone) add and remove `do-not-merge/hold`. Draft PRs carry
  `do-not-merge/work-in-progress` until marked ready.
- `/retest` reruns failed jobs and `/test <job>` or `/test all` starts jobs; anyone may use them
  on a trusted PR. `/ok-to-test` from an `openshift` org member or repository collaborator
  trusts an outside author's PR.

## Public repository

- Never commit customer or support material, credentials, account IDs, private lab
  inventories, raw Jira exports or internal chat. Cite internal sources by ticket key or link
  and summarize them.
- Never push the internal prototype's history; import a reviewed snapshot
  (`plans/context/evpn-aws/source-audit.md#0-public-import`).
