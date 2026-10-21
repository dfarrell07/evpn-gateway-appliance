#!/usr/bin/env bash
# Build the appliance with its embedded payloads, then exercise its offline services.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
: "${SOURCE_REVISION:?set SOURCE_REVISION to the tested Git commit}"
: "${REGISTRY_AUTH_FILE:?set REGISTRY_AUTH_FILE to a registry auth file outside image/}"
: "${ARTIFACT_DIR:?set ARTIFACT_DIR to an absolute output directory}"
if [[ ! $SOURCE_REVISION =~ ^[[:xdigit:]]{40}$ || $ARTIFACT_DIR != /* ]]; then
  echo "expected a full source revision and an absolute artifact directory" >&2
  exit 2
fi
auth=$(realpath -e -- "$REGISTRY_AUTH_FILE")
if [[ ! -f $auth || ! -r $auth || $auth == "$root/image/"* ]]; then
  echo "registry auth must be a readable file outside the image build context" >&2
  exit 2
fi
mkdir -p -- "$ARTIFACT_DIR"
ARTIFACT_DIR=$(realpath -e -- "$ARTIFACT_DIR")
# Never associate a new revision with outputs left by an earlier run.
if [[ ! -r $ARTIFACT_DIR || ! -x $ARTIFACT_DIR ]] || (
  shopt -s nullglob dotglob
  entries=("$ARTIFACT_DIR"/*)
  ((${#entries[@]} != 0))
); then
  echo "artifact directory must be readable, searchable, and empty" >&2
  exit 2
fi
printf '%s\n' "$SOURCE_REVISION" >"$ARTIFACT_DIR/source-revision.txt"

# Reject an unsuitable runner before downloading images or building anything.
podman info --format '{{.Host.CgroupsVersion}} {{.Host.Security.Rootless}} {{.Version.Version}}' \
  >"$ARTIFACT_DIR/host-podman.txt"
read -r cgroups rootless _ <"$ARTIFACT_DIR/host-podman.txt"
if [[ $cgroups != v2 || $rootless != false ]]; then
  echo "appliance runtime requires rootful Podman with cgroup v2" >&2
  exit 2
fi

printf -v tag 'localhost/ega-runtime-%08x' "$SRANDOM"
base_image="$tag:base"
appliance_image="$tag:appliance"
remove_images() {
  local containers status=0
  # An interrupted build leaves its Buildah working container, which keeps a copy of the
  # registry secret. Buildah names it after its base, this run's tag of the base image.
  # With the smoke's cleanup (up to 97s), these bounds total 160s, inside the 3m that the
  # documented caller's --kill-after allows after cancellation.
  containers=$(timeout --kill-after=1s 10s podman ps --all --external --quiet \
    --filter "name=^${tag#localhost/}-working-container(-[0-9]+)?\$") || status=$?
  if [[ -n $containers ]]; then
    # shellcheck disable=SC2086 # one container ID per word
    timeout --kill-after=1s 20s podman rm --force $containers || status=$?
  fi
  # Removing the base tag leaves the pulled base image.
  timeout --kill-after=1s 30s podman image rm --ignore "$appliance_image" "$base_image" || status=$?
  return "$status"
}
cleanup() {
  local status=$?
  # Guard before dropping the EXIT trap: a second signal must not cut cleanup short.
  trap : INT TERM
  trap - EXIT
  set +e
  if ! remove_images 2>&1 | (trap '' INT TERM; exec tee "$ARTIFACT_DIR/image-cleanup.log") >/dev/null; then
    echo "failed to remove runtime test containers or images; see image-cleanup.log" >&2
    if [[ $status == 0 ]]; then status=1; fi
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# Cancellation can close the output reader before cleanup reports an error.
trap '' PIPE

containerfile=$root/image/rhel10/Containerfile
base=${BOOTC_BASE:-$(sed -n 's/^ARG BOOTC_BASE=//p' "$containerfile")}
if [[ -z $base ]]; then
  echo "no BOOTC_BASE override or Containerfile default" >&2
  exit 2
fi
echo "Pulling base $base"
podman pull --authfile "$auth" "$base" 2>&1 | tee "$ARTIFACT_DIR/base-pull.log"
podman tag "$base" "$base_image"
printf '%s\n' "$base" >"$ARTIFACT_DIR/base-image.txt"
podman image inspect --format '{{.Id}} {{.Digest}}' "$base_image" >>"$ARTIFACT_DIR/base-image.txt"

# Build from the local tag; only the payload step reads the secret.
# Disable layer caching so a completed build leaves no intermediate images.
# VM teardown handles a working container left by a forced kill.
build_args=(--layers=false --pull=never --secret "id=dockerconfig,src=$auth"
  --build-arg "BOOTC_BASE=$base_image" --label "org.opencontainers.image.revision=$SOURCE_REVISION")
for name in FRR_IMAGE NODE_EXPORTER_IMAGE; do
  if [[ -n ${!name:-} ]]; then build_args+=(--build-arg "$name=${!name}"); fi
done

echo "Building appliance from source $SOURCE_REVISION"
podman build "${build_args[@]}" \
  --iidfile "$ARTIFACT_DIR/appliance-image.id" -t "$appliance_image" \
  -f "$containerfile" "$root/image/rhel10" 2>&1 | tee "$ARTIFACT_DIR/appliance-build.log"

echo "Checking services and restart with the container network disabled"
ARTIFACT_DIR="$ARTIFACT_DIR/smoke" \
  bash "$root/image/tools/smoke-nested.sh" "$appliance_image" 2>&1 | tee "$ARTIFACT_DIR/smoke.log"
