#!/bin/bash
set -eu
for dir in /usr/lib/containers-image-cache/*/; do
    dir=${dir%/}
    [[ -f ${dir}/manifest.json ]] || continue
    name=${dir##*/}
    # An upgrade moves each tag to its new image. Remove the replaced images before
    # loading, so that a store they filled up recovers.
    podman image prune --force || echo "could not remove the replaced payload images" >&2
    skopeo copy --preserve-digests "dir:${dir}" "containers-storage:${name}:embedded"
done
