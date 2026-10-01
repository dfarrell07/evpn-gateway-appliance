# Agent instructions

This repository currently holds planning context for the EVPN Gateway Appliance (EGA),
not product source; check the tree before assuming code exists.

- Start at `plans/context/evpn-aws/agent-guide.md`. It lists the requirements, the
  verified facts that are easy to get wrong, and which document to read for which task.
- Jira acceptance criteria are the requirements. A decision exists only when
  `plans/context/evpn-aws/kickoff-decisions.md` records its owner and date; everything
  else in those documents is a proposal.
- This repository is public. Commit no customer or support material, credentials, private
  lab inventories, raw Jira exports or internal chat. Run
  `make verify` before committing and again before pushing; it runs `gitleaks` over the tree, the
  commits you would publish and their messages, and `lychee` over the plans' links. It needs both
  tools installed; the rules are in `.gitleaks.toml`.
- Never push the internal prototype's git history here; import a reviewed snapshot
  (`plans/context/evpn-aws/source-audit.md#0-public-import`).
