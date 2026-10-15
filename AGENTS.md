# Agent instructions

EVPN Gateway Appliance (EGA) connects OpenShift's EVPN to AWS through a bootc image,
disk images, an AMI and an Ansible collection. This public repository holds the
collection (`ansible/`), CI entry points and the delivery plans; check the tree before
assuming other product source exists.

- Start at `plans/context/evpn-aws/agent-guide.md` and read only the documents its
  reading map lists for the task.
- Jira acceptance criteria are the requirements. A decision exists only when
  `plans/context/evpn-aws/kickoff-decisions.md` records its owner and date;
  everything else in the plans is a proposal.
- Do not rename a plan file, renumber a decision or retitle a heading or audit row that source
  comments cite (`grep` for the title first): source comments and PRs cite them.
- Prefer maintained tools and existing repository patterns to custom code. For CI, follow
  `plans/context/evpn-aws/ci-source.md#how-to-add-a-check`.
- Start commit and PR titles with the Jira key (`CORENET-1234: ...`) and sign off
  every commit (`git commit -s`).

## Verify

```bash
make check OFFLINE=1              # before committing and again before pushing
make check USE_IMAGE=0            # adds network checks; needs host tools and authenticated gh
make check USE_IMAGE=0 TERMS=path # optional private name list kept outside the repo
```

`make verify OFFLINE=1` is the gate Prow runs; `check` is the same target. By default `make`
builds and runs the CI image from `Dockerfile.ci`.

## Public repository

- Commit no customer or support material, credentials, private lab inventories,
  account IDs, raw Jira exports or internal chat. Cite internal sources by ticket key
  or link and summarize the finding.
- Never push the internal prototype's history; import a reviewed snapshot
  (`plans/context/evpn-aws/source-audit.md#0-public-import`).
