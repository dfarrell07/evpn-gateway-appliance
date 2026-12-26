#!/bin/bash
set -eu
# An upgrade moves each tag to its new image. Remove the replaced images before loading,
# so that a store they filled up recovers, and after, so that none is left until next boot.
prune() { podman image prune --force || echo "could not remove the replaced payload images" >&2; }
prune
for dir in /usr/lib/containers-image-cache/*/; do
    dir=${dir%/}
    [[ -f ${dir}/manifest.json ]] || continue
    name=${dir##*/}
    skopeo copy --preserve-digests "dir:${dir}" "containers-storage:${name}:embedded"
done
prune
