#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -ne 1 ]]; then
  echo "usage: $0 IMAGE" >&2
  exit 2
fi
image=$1

command -v podman >/dev/null || { echo "prerequisite unavailable: podman" >&2; exit 2; }
podman_info=$(mktemp)
podman_error=$(mktemp)
if ! podman info --format '{{.Host.CgroupsVersion}} {{.Host.Security.Rootless}}' >"$podman_info" 2>"$podman_error"; then
  echo "prerequisite unavailable: podman cannot inspect the runtime" >&2
  sed -n '1,12p' "$podman_error" >&2
  rm -f "$podman_info" "$podman_error"
  exit 2
fi
read -r cgroup_version _ <"$podman_info"
rm -f "$podman_info" "$podman_error"
if [[ $cgroup_version != v2 ]]; then
  echo "prerequisite unavailable: nested smoke requires cgroup v2 (got $cgroup_version)" >&2
  exit 2
fi
if ! python3 -c 'import ctypes, os, sys
libc = ctypes.CDLL(None, use_errno=True)
fd = libc.inotify_init1(0)
if fd < 0:
    sys.exit(1)
os.close(fd)'; then
  limit=$(cat /proc/sys/fs/inotify/max_user_instances 2>/dev/null || echo unknown)
  echo "prerequisite unavailable: this user cannot create an inotify instance (fs.inotify.max_user_instances=$limit). systemd needs one to stay up as PID 1." >&2
  exit 2
fi

storage_conf="$(dirname "$0")/../rhel10/storage.conf"
if [[ ! -f $storage_conf ]]; then
  echo "prerequisite unavailable: $storage_conf" >&2
  exit 2
fi

if [[ -n ${ARTIFACT_DIR:-} ]]; then
  mkdir -p -- "$ARTIFACT_DIR"
fi
work=$(mktemp -d)
container_name="ega-smoke-${work##*/}"
started=false

diagnostics() {
  # The logging pipeline runs this function in a subshell; keep cleanup's signal guard.
  trap : INT TERM
  # Select fields explicitly: full container inspection can contain credentials.
  timeout --kill-after=1s 4s podman inspect --format \
    '{{.Id}} {{.State.Status}} {{.State.ExitCode}}' "$container_name" || true
  timeout --kill-after=1s 4s podman exec "$container_name" systemctl --no-pager status \
    payload-load.service frr-container.service node-exporter.service || true
  timeout --kill-after=1s 4s podman exec "$container_name" journalctl --no-pager -n 80 \
    -u payload-load.service -u frr-container.service -u node-exporter.service || true
  # The nested Podman comes from the base's repositories at build time, so record it.
  timeout --kill-after=1s 4s podman exec "$container_name" podman info \
    --format '{{.Store.GraphDriverName}} {{.Version.Version}}' || true
  timeout --kill-after=1s 4s podman exec "$container_name" podman ps -a \
    --format '{{.Names}} {{.Status}}' || true
  # Systemd's boot output is the only record if exec never works.
  timeout --kill-after=1s 10s podman logs --tail 200 "$container_name" || true
}

cleanup() {
  local status=$?
  local cleanup_log=/dev/null
  # Guard before dropping the EXIT trap: a second signal must not cut cleanup short.
  # Each step is bounded and checks its own status.
  trap : INT TERM
  trap - EXIT
  set +e
  if [[ $started == true ]]; then
    if [[ -n ${ARTIFACT_DIR:-} ]]; then
      cleanup_log=$ARTIFACT_DIR/runtime.txt
      if ! diagnostics 2>&1 | (trap '' INT TERM; exec tee "$ARTIFACT_DIR/runtime.txt") >/dev/null; then
        echo "failed to save smoke diagnostics" >&2
        if [[ $status == 0 ]]; then status=1; fi
      fi
    else
      diagnostics >&2
    fi
    # Bound systemd's stop grace and allow removal of the nested VFS store.
    # Podman can raise SIGPIPE on a stop warning if the caller's reader has gone.
    if ! timeout --kill-after=1s 1m podman rm -f --time 1 --ignore "$container_name" 2>&1 \
        | (trap '' INT TERM; exec tee -a "$cleanup_log") >/dev/null; then
      echo "failed to remove smoke container $container_name" >&2
      if [[ $status == 0 ]]; then status=1; fi
    fi
  fi
  if ! rm -rf -- "$work"; then
    if [[ $status == 0 ]]; then status=1; fi
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# The caller's output reader can exit first on cancellation. Without this, bash's
# report of a terminated child raises SIGPIPE, which sets status 141 and can end
# cleanup at its first write to stderr.
trap '' PIPE

# Copy the drop-in so :Z relabels the copy, not the checkout.
cp -- "$storage_conf" "$work/storage.conf"
mkdir -- "$work/frr"
printf '%s\n' 'bgpd=yes' 'bfdd=yes' >"$work/frr/daemons"
printf '%s\n' 'service integrated-vtysh-config' >"$work/frr/vtysh.conf"
cat >"$work/frr/frr.conf" <<'EOF'
hostname ega-smoke
frr defaults traditional
log stdout
router bgp 65000
 bgp router-id 192.0.2.1
EOF

# The image's storage settings are for a booted host; this nested Podman needs VFS.
# Also mask the base's vendor drop-ins by name: a later drop-in alone leaves the vendor
# image store and overlay options in effect.
started=true
podman run -d -t --name "$container_name" --pull=never --privileged --network none --cgroupns=host --systemd=always \
  -v "$work/frr:/etc/frr:Z" \
  -v "$work/storage.conf:/etc/containers/storage.conf:Z" \
  -v "$work/storage.conf:/etc/containers/storage.conf.d/00-vendor.conf:Z" \
  -v "$work/storage.conf:/etc/containers/storage.rootful.conf.d/00-vendor-rootful.conf:Z" \
  "$image" /sbin/init

# Bound each probe so a hung command fails its poll instead of the caller's deadline.
# --foreground keeps it in our process group, so the caller's timeout still reaches it.
# Status 2 means the container has exited, so polling cannot succeed.
probe() {
  local status=0
  timeout --foreground --kill-after=5s 30s podman exec "$@" 2>"$work/probe.err" || status=$?
  if [[ $status -ne 0 ]] && grep -q 'state improper' "$work/probe.err"; then
    cat "$work/probe.err" >&2
    status=2
  fi
  return "$status"
}

ready() {
  local unit
  for unit in payload-load.service frr-container.service node-exporter.service; do
    probe "$container_name" systemctl is-active --quiet "$unit" || return
  done
  # vtysh can exit zero when the BGP instance is missing. Check the fixture state.
  probe "$container_name" podman exec frr vtysh -c 'show bgp ipv4 unicast json' \
    | probe -i "$container_name" python3 -c '
import json, sys
try:
    bgp = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
sys.exit(not isinstance(bgp, dict) or bgp.get("localAS") != 65000
         or bgp.get("routerId") != "192.0.2.1")
' || return
  # Podman forwards the host's proxy settings into the container; loopback must bypass them.
  probe "$container_name" python3 -c '
import urllib.request
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
print(opener.open("http://127.0.0.1:9100/metrics", timeout=5).read().decode())
' | grep '^node_exporter_build_info{' >/dev/null
}

# Poll against a clock, not a count: one hung probe can take its full timeout every poll.
wait_ready() {
  local deadline rc
  deadline=$(($(date +%s) + 300))
  while (($(date +%s) < deadline)); do
    ready && return 0
    rc=$?
    if [[ $rc -eq 2 ]]; then
      echo "container exited before FRR and node-exporter were ready during $1" >&2
      return 1
    fi
    sleep 1
  done
  echo "FRR and node-exporter did not become ready during $1" >&2
  return 1
}

# Options would mean an inherited drop-in, such as the bootc image store, still applies.
wait_store() {
  local deadline rc store=""
  deadline=$(($(date +%s) + 300))
  while (($(date +%s) < deadline)); do
    rc=0
    store=$(probe "$container_name" podman info \
      --format '{{.Store.GraphDriverName}} {{len .Store.GraphOptions}}') || rc=$?
    if [[ $rc -eq 2 ]]; then
      echo "container exited before its nested store was ready" >&2
      return 1
    fi
    if [[ $rc -eq 0 && $store == "vfs 0" ]]; then
      return 0
    fi
    sleep 1
  done
  echo "nested smoke requires VFS storage without store options (got driver and option count: ${store:-unknown})" >&2
  return 1
}

report_binary() {
  local payload=$1
  shift
  echo "Binary inventory for container $payload:"
  timeout --foreground --kill-after=5s 30s \
    podman exec -i "$container_name" podman exec -i "$payload" sh -es -- "$@" <<'EOF'
name=$1
shift
binary=$(command -v "$name") || {
  echo "missing binary: $name" >&2
  exit 1
}
test -x "$binary" || {
  echo "binary is not executable: $binary" >&2
  exit 1
}
TZ=UTC stat -L --printf='path=%n\nsize_bytes=%s\nmodified=%y\nmode=%A\n' "$binary"
sha256sum "$binary"
if [ "$#" -gt 0 ]; then
  "$binary" "$@" 2>&1
fi
EOF
}

wait_store
wait_ready startup

report_binary frr /usr/lib/frr/bgpd --version
report_binary frr /usr/lib/frr/bfdd --version
report_binary node_exporter node_exporter --version
report_binary frr /frr-metrics

timeout --foreground --kill-after=5s 2m \
  podman exec "$container_name" systemctl restart frr-container.service node-exporter.service
wait_ready restart

echo "nested offline smoke passed for $image (this does not qualify bootc install, upgrade, rollback, or VM boot)"
