# Contributing

- Open pull requests against `main`. Start the title with a Jira key (`CORENET-1234: ...`) or
  `NO-JIRA:`. Prow merges a pull request once it has the `approved` (from an [OWNERS](OWNERS)
  approver), `lgtm` and `verified` labels and its required jobs pass.
- Sign off every commit (`git commit -s`) for the
  [Developer Certificate of Origin](https://developercertificate.org/).
- Run `make check OFFLINE=1` before pushing. It is Prow's verify gate: it lints YAML, Markdown,
  Python, shell, Dockerfiles and the Ansible collection, then builds and installs the
  collection.
- Add tests with new or changed behavior, in the same pull request: a Molecule scenario under
  `ansible/extensions/molecule/`, the emulated end-to-end lane in `test/e2e/`, or a check in
  `make check`. Fix lint findings rather than suppressing them; any ignore needs a comment
  that justifies it.
- Never commit credentials, account IDs, customer or support material, or private lab
  inventories.
