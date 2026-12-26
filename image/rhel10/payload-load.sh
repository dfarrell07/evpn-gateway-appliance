#!/bin/bash
set -eu
for dir in /usr/lib/containers-image-cache/*/; do
    dir=${dir%/}
    [[ -f ${dir}/manifest.json ]] || continue
    name=${dir##*/}
    old=$(podman image inspect --format '{{.Id}}' "${name}:embedded" 2>/dev/null || true)
    skopeo copy --preserve-digests "dir:${dir}" "containers-storage:${name}:embedded"
    new=$(podman image inspect --format '{{.Id}}' "${name}:embedded")
    # A bootc upgrade moves the tag to the new payload, and the old one stays as an untagged image on /var.
    # Removal is best effort: an image a container still uses is kept.
    if [[ -n ${old} && ${old} != "${new}" ]]; then
        podman rmi "${old}" >/dev/null 2>&1 || true
    fi
done
