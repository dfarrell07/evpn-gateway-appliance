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

config=$(mktemp -d)
storage_conf_mount=$(mktemp)
cp "$storage_conf" "$storage_conf_mount"
container_id=""
cleanup() {
  status=$?
  if [[ -n $container_id ]]; then
    if [[ $status -ne 0 ]]; then
      podman logs "$container_id" >&2 || true
      podman exec "$container_id" journalctl --no-pager -n 80 \
        -u payload-load.service -u frr-container.service -u node-exporter.service >&2 || true
    fi
    podman rm -f "$container_id" >/dev/null 2>&1 || true
  fi
  rm -f "$storage_conf_mount"
  rm -rf "$config"
}
trap cleanup EXIT

printf '%s\n' 'bgpd=yes' 'bfdd=yes' >"$config/daemons"
cat >"$config/frr.conf" <<'EOF'
hostname ega-smoke
frr defaults traditional
service integrated-vtysh-config
log stdout
router bgp 65000
 bgp router-id 192.0.2.1
EOF

container_id=$(podman run -d -t --pull=never --privileged --network none --cgroupns=host --systemd=always \
  -v "$config:/etc/frr:Z" \
  -v "$storage_conf_mount:/etc/containers/storage.conf.d/99-evpn-vfs.conf:Z" \
  "$image" /sbin/init)

exec_in() {
  local err
  err=$(mktemp)
  if podman exec "$container_id" "$@" 2>"$err"; then
    rm -f "$err"
    return 0
  fi
  if grep -q 'state improper' "$err"; then
    cat "$err" >&2
    rm -f "$err"
    return 2
  fi
  rm -f "$err"
  return 1
}

wait_driver() {
  local driver
  for _ in $(seq 1 60); do
    driver=$(podman exec "$container_id" podman info --format '{{.Store.GraphDriverName}}' 2>/dev/null || true)
    if [[ $driver == vfs ]]; then
      return 0
    fi
    sleep 1
  done
  echo "podman graph driver is ${driver:-unknown}, want vfs" >&2
  return 1
}

ready() {
  local unit metrics rc
  for unit in payload-load.service frr-container.service node-exporter.service; do
    exec_in systemctl is-active --quiet "$unit" || return $?
  done
  exec_in podman exec frr vtysh -c 'show bgp summary' || return $?
  metrics=$(mktemp)
  exec_in python3 -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:9100/metrics", timeout=5).read().decode())' >"$metrics"
  rc=$?
  if [[ $rc -ne 0 ]]; then
    rm -f "$metrics"
    return "$rc"
  fi
  grep '^node_exporter_build_info{' "$metrics" >/dev/null
  rc=$?
  rm -f "$metrics"
  return "$rc"
}

wait_ready() {
  local rc
  for _ in $(seq 1 60); do
    ready && return 0
    rc=$?
    if [[ $rc -eq 2 ]]; then
      echo "container exited before FRR and node-exporter were ready" >&2
      return 1
    fi
    sleep 1
  done
  echo "FRR and node-exporter did not become ready" >&2
  return 1
}

report_binary() {
  local payload=$1
  shift
  echo "Binary inventory for container $payload:"
  podman exec -i "$container_id" podman exec -i "$payload" sh -es -- "$@" <<'EOF'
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

wait_driver
wait_ready

report_binary frr /usr/lib/frr/bgpd --version
report_binary frr /usr/lib/frr/bfdd --version
report_binary node_exporter node_exporter --version
report_binary frr /frr-metrics

podman exec "$container_id" systemctl restart frr-container.service node-exporter.service
wait_ready

echo "nested offline smoke passed for $image (this does not qualify bootc install, upgrade, rollback, or VM boot)"
