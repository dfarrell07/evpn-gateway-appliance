# Markdown CI tooling

`make lint-markdown` checks Git-tracked and new unignored `*.md` files. It also
runs through `make check` and `make verify`, including `OFFLINE=1`. The root profile
checks headings, lists, tables and code fences without modifying source files. Stage
file deletions before checking; tracked paths missing from the source tree fail.

The [configuration](../../.markdownlint-cli2.jsonc) allows long lines and required
tabs in Make/diff examples, including `makefile` and `patch` fences. Only `CLAUDE.md`
is exempt from the first-heading rule because it begins with an import. The root
profile disables inline suppression and fixes; review nested configuration, which
can override its settings.

[Dockerfile.ci](../../Dockerfile.ci) installs this CI-only package from the
[npm lock](package-lock.json), enforcing engine requirements and disabling
install scripts.
Verification uses the installed CLI without downloading packages.
For host lint, use Node >=22 and the same locked package:

```bash
npm ci --prefix ci/markdownlint --omit=dev --ignore-scripts --engine-strict
PATH="$PWD/ci/markdownlint/node_modules/.bin:$PATH" make lint-markdown USE_IMAGE=0
```

Full host checks (`make check USE_IMAGE=0`) also need the other CI tools from
`Dockerfile.ci` and an authenticated `gh`.

Use host mode in linked Git worktrees: the current image build copies `.git`
without the external Git directory it references.

The smol-toml override fixes
[GHSA-r4xh-jqrq-34v2](https://github.com/advisories/GHSA-r4xh-jqrq-34v2).
Remove it when markdownlint-cli2 depends on a patched parser.

The [braces](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm) and
[KaTeX](https://github.com/advisories/GHSA-238p-pmpm-9mq7) advisories remain.
The tested profile uses literal paths and does not render HTML. Recheck
those assumptions when changing its configuration.

[Prow's runner configuration](https://github.com/openshift/release/blob/fbf3035dcf9869169a86a3658d74085119487570/ci-operator/config/openshift/evpn-gateway-appliance/openshift-evpn-gateway-appliance-main.yaml)
overrides the Dockerfile's base. Verify tool updates locally and in Prow's image
and verify jobs.
