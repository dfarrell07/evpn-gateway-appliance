#!/usr/bin/env bash
# Assert the built collection tarball ships only approved paths; prints the MANIFEST.json digest to record (ci-bootstrap-spec.md).
# Usage: tools/check-collection-tarball.sh <path-to-tarball>
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "usage: $0 <tarball>" >&2
  exit 2
fi

tarball=$1
files=$(tar tzf "$tarball")

# Keep in sync with build_ignore in galaxy.yml.
allowed='^(MANIFEST\.json|FILES\.json|README\.md|LICENSE|galaxy\.yml|bindep\.txt|requirements\.txt|meta/|roles/|plugins/|playbooks/|docs/|changelogs/|tests/$|tests/sanity/)'

if grep -Ev "$allowed" <<<"$files"; then
  echo "error: unapproved paths in tarball (see above)" >&2
  exit 1
fi

# 7515: the shipped collection carries no test fixture. The standalone workload VTEP and the
# simulated on-prem hosts live only in the test collection (test/ansible), and no shipped role
# or playbook calls into it. Documentation may name the test collection.
repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
test_roles=$(find "$repo_root/test/ansible/roles" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | paste -sd '|')
# Whole identifiers only: a product name that merely contains a fixture name is not a reference.
fixtures="\b(network\.evpn_gateway_test|frr-workload-vtep${test_roles:+|$test_roles})\b"
if [ -n "$test_roles" ] && grep -E "^roles/($test_roles)/" <<<"$files"; then
  echo "error: test fixture role in tarball (see above)" >&2
  exit 1
fi
tree=$(mktemp -d)
trap 'rm -rf "$tree"' EXIT
tar xzf "$tarball" -C "$tree"
if grep -rnE --exclude-dir=docs --exclude='*.md' "$fixtures" "$tree" | sed "s#^$tree/##" | grep .; then
  echo "error: shipped content references a test fixture (see above)" >&2
  exit 1
fi

for need in meta/runtime.yml README.md; do
  grep -qx "$need" <<<"$files" || { echo "error: missing required $need" >&2; exit 1; }
done

tar xzOf "$tarball" MANIFEST.json | sha256sum | cut -d' ' -f1
