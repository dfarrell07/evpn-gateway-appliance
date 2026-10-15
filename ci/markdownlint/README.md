# Markdown CI tooling

`make check-markdown`, part of `make check` and `make verify`, runs
[markdownlint-cli2](https://github.com/DavidAnson/markdownlint-cli2) on Git-tracked and
new unignored `*.md` files with the root [configuration](../../.markdownlint-cli2.jsonc).

[Dockerfile.ci](../../Dockerfile.ci) installs the CLI from this directory's
[npm lock](package-lock.json) with install scripts disabled. To lint on the host,
use Node >=22:

```bash
npm ci --prefix ci/markdownlint --ignore-scripts --engine-strict
PATH="$PWD/ci/markdownlint/node_modules/.bin:$PATH" make check-markdown USE_IMAGE=0
```

The `smol-toml` override fixes
[GHSA-r4xh-jqrq-34v2](https://github.com/advisories/GHSA-r4xh-jqrq-34v2); remove it
once markdownlint-cli2 depends on a patched release. The open
[braces](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm) and
[KaTeX](https://github.com/advisories/GHSA-238p-pmpm-9mq7) advisories do not apply
while the check passes literal paths and renders no HTML.
