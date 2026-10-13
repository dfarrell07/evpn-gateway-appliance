# Markdown CI tooling

markdownlint-cli2 will check headings, lists, tables and code fences in the
maintained plans. It runs on the existing Node runtime and supports literal file
paths for Git-selected inputs.

[Dockerfile.ci](../../Dockerfile.ci) installs this CI-only package from the
[npm lock](package-lock.json), enforcing engine requirements and disabling
install scripts.
Verification uses the installed CLI without downloading packages.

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
