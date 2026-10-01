# One entry point for developers and CI. Each target calls a maintained tool; versions are
# pinned in the CI tool image (see plans/context/evpn-aws/ci-bootstrap-spec.md).
# RANGE is the commits a push would publish: origin/main..HEAD, or the PR range in CI.
RANGE ?= origin/main..HEAD
MARKDOWN := plans AGENTS.md

.PHONY: verify secrets links links-online jira-status
verify: secrets links

# Tree, then history, then commit messages. gitleaks exits 0 on a range it cannot resolve or
# that holds no commits and does not read commit messages, so the first check closes the former
# and the last two lines the latter (sign-off trailers carry addresses by design).
secrets:
	gitleaks dir . --redact --no-banner
	@test "$$(git rev-list --count $(RANGE))" -gt 0 || { echo "RANGE $(RANGE) is unresolvable or empty" >&2; exit 1; }
	gitleaks git . --redact --no-banner --log-opts "$(RANGE)"
	git log --format=%B $(RANGE) | grep -viE '^(signed-off-by|co-authored-by):' | gitleaks stdin --redact --no-banner

links:
	lychee --offline $(MARKDOWN)

links-online:
	lychee $(MARKDOWN)

# Current status of every Jira key the plans cite; needs an authenticated `acli`.
jira-status:
	acli jira workitem search --paginate --csv --fields key,status,assignee,summary --jql "key in ($$(grep -rhoE '\b[A-Z][A-Z0-9]{1,9}-[0-9]{1,6}\b' $(MARKDOWN) | grep -vE '^(SHA|UTF|RFC|ISO|TLS|MD|CVE|RHBA|RHSA|RHEA|OKEP|EC|L14)-' | sort -u | paste -sd,))"
