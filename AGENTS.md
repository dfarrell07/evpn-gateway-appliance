# Agent instructions

EVPN Gateway Appliance (EGA) connects OpenShift's EVPN to AWS through a bootc image,
disk images, an AMI and an Ansible collection. OpenShift Core Networking owns this
public repository. People start at `plans/context/evpn-aws/README.md`.

## Orient

- Run `ls` to see what is present; product source and planning may arrive separately.
- Open `plans/context/evpn-aws/agent-guide.md` and use its reading map to read only
  the documents relevant to the task.
- Jira acceptance criteria are the requirements. A decision exists only when
  `plans/context/evpn-aws/kickoff-decisions.md` records its owner and date;
  everything else in the plans is a proposal.
- Do not rename a plan file or renumber a decision: source comments and PRs cite them.

## Deliver a complete change

- Group a complete feature in one PR. Use atomic commits when they clarify review or
  history; do not turn each implementation step into a separate PR. Split for an
  actual external prerequisite or an independently useful change.
- Start with maintained tools and established repository patterns. Add custom code
  only for a requirement they cannot cover. Keep plans focused on needed outcomes,
  dependencies and open decisions; omit speculative machinery and repeated explanations.
- For CI, inspect the active runner before choosing where to install tools. Include
  required pins, native configuration, Make wiring and source fixes in the feature.
  Local Make uses `Dockerfile.ci`; check Prow's configuration for its image source and
  base overrides. Add checks as direct `check` prerequisites in `rules.mk`; preserve
  `verify: check`. Use the agent guide's CI reading map for check-specific requirements.
- Start commit and PR titles with the Jira key (`CORENET-1234: ...`) and sign off
  every commit (`git commit -s`).

## Verify

```bash
make check OFFLINE=1              # before committing and again before pushing
make check USE_IMAGE=0            # also network checks; needs authenticated gh
make check USE_IMAGE=0 TERMS=path # optional private name list outside the repo
```

`make verify` is the same gate. Local commands build and run the CI image by default;
`OFFLINE=1` skips network checks, not image-build downloads. `USE_IMAGE=0` uses host
tools, which must provide the tools used by the targets; pins live in `Dockerfile.ci`
and its referenced manifests. Use the Make gate rather than invoking a subset of checks.

For a new CI check, exercise representative valid inputs and a seeded defect through
its target and the shared gate. Keep private fixtures and reports outside the repository.
Check changed behavior with relevant tests; planning illustrations do not qualify product
behavior. Report local and Prow results separately, including checks still pending.

## Public sources and evidence

- Commit no customer or support material, credentials, private lab inventories,
  account IDs, raw Jira exports or internal chat. Cite internal sources by ticket key
  or link and summarize the finding. Never push the internal prototype's history;
  import a reviewed snapshot (`plans/context/evpn-aws/source-audit.md#0-public-import`).
- Cite a repository, revision and path for implementation claims. Distinguish merged
  code, deployed capability and qualified behavior.
