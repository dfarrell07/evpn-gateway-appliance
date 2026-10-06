.PHONY: verify check secrets

# Static source checks. The single entry point CI runs; add more as prerequisites.
verify: check

# Public-safety gate for this PUBLIC repository.
#
#   make check              full run (corpus link/pin checks need network + authenticated gh)
#   make check OFFLINE=1    skip the network/gh checks (link + pin resolution)
#   make check TERMS=path   also screen for customer/partner/account names listed in `path`
#                           (one case-insensitive term per line, `#` comments allowed; keep that
#                           file OUTSIDE the repo; never commit it)
#
# The secret scan is gitleaks, configured in .gitleaks.toml and installed in Dockerfile.root.
# The corpus checkers (check-all.sh and friends) are stdlib-only Python; they need just python3
# plus curl/gh at runtime for the network checks.

TOOLS := plans/context/evpn-aws/tools
TERMS ?=
# A failure on the left of a pipe must fail the recipe, not pass an empty list to the right.
SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c

check: secrets
	# Corpus checkers over the planning docs: link + anchor + pin resolution and
	# embedded-snippet tests (check-all.sh bundles them).
	$(TOOLS)/check-all.sh $(if $(OFFLINE),--offline,)

# Public-exposure scan of the files a commit could hold: tracked and new-but-not-ignored, as the
# working tree has them (emails, non-private IPs, AWS account IDs, keys and tokens, internal
# links; see .gitleaks.toml). Gitignored local artifacts (generated inventory, keys) stay out,
# which `gitleaks dir .` would not do, so the scan runs on a copy of just those files.
# `gitleaks:allow` on a line accepts a known false positive.
secrets:
	d=$$(mktemp -d); trap 'rm -rf "$$d"' EXIT; \
	git ls-files -z -c -o --exclude-standard | tar --null -T - --ignore-failed-read -cf - | tar -xf - -C "$$d"; \
	test -n "$$(find "$$d" -type f -print -quit)" || { echo "no files to scan" >&2; exit 1; }; \
	cd "$$d"; \
	gitleaks dir . --config "$(CURDIR)/.gitleaks.toml" --redact --no-banner; \
	if [ -n "$(TERMS)" ]; then \
	  t="$(abspath $(TERMS))"; \
	  test -r "$$t" || { echo "TERMS file $$t is not readable" >&2; exit 1; }; \
	  rc=0; grep -rnIiF -f <(grep -vE '^[[:space:]]*(\#|$$)' "$$t") . || rc=$$?; \
	  test "$$rc" -eq 1 || { echo "a TERMS entry appears in a file above, or grep failed (status $$rc)" >&2; exit 1; }; \
	fi
