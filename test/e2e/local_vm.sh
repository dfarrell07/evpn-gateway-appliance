#!/usr/bin/env bash
# Boot a disposable local KVM guest that meets run_remote.sh's target contract (podman, skopeo,
# make, podman.socket, passwordless sudo), so the e2e lane runs without root on this host:
#
#   eval "$(test/e2e/local_vm.sh up)"      # prints SSH_REMOTE and SSH_OPTS
#   FRR_IMAGE=... NODE_EXPORTER_IMAGE=... test/e2e/run_remote.sh
#   test/e2e/local_vm.sh down
#
# Needs read/write /dev/kvm, qemu-system-x86_64, qemu-img, genisoimage, curl and ssh. The guest
# uses QEMU user networking, so only 127.0.0.1:EGA_VM_SSH_PORT is exposed. State lives in
# EGA_VM_DIR; the base image is downloaded once and checked against a pinned SHA-256.
set -euo pipefail

readonly IMAGE_NAME=CentOS-Stream-GenericCloud-10-20261106.0.x86_64.qcow2
readonly IMAGE_URL="https://cloud.centos.org/centos/10-stream/x86_64/images/${IMAGE_NAME}"
readonly IMAGE_SHA256=c708f66fdb4124740be637cfd0b5533990cc9a7b6f9579eb00f014fa8225032e
readonly DIR="${EGA_VM_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/ega-e2e-vm}"
readonly PORT="${EGA_VM_SSH_PORT:-2222}"
readonly CPUS="${EGA_VM_CPUS:-4}"
readonly MEMORY_MB="${EGA_VM_MEMORY_MB:-8192}"
readonly DISK_SIZE="${EGA_VM_DISK_SIZE:-80G}"
readonly SSH_OPTS="-o Port=${PORT} -i ${DIR}/id_ed25519 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR"
readonly SSH_REMOTE=ega@127.0.0.1

vm_ssh() {
	# shellcheck disable=SC2086 # SSH_OPTS is a word-split option list, as in run_remote.sh
	ssh ${SSH_OPTS} -o ConnectTimeout=5 "${SSH_REMOTE}" "$@"
}

running() { [[ -f "${DIR}/vm.pid" ]] && kill -0 "$(cat "${DIR}/vm.pid")" 2>/dev/null; }

up() {
	mkdir -p "${DIR}"
	if [[ ! -f "${DIR}/${IMAGE_NAME}" ]]; then
		curl -fsSL --retry 3 -o "${DIR}/${IMAGE_NAME}.part" "${IMAGE_URL}" >&2
		echo "${IMAGE_SHA256}  ${DIR}/${IMAGE_NAME}.part" | sha256sum -c --quiet
		mv "${DIR}/${IMAGE_NAME}.part" "${DIR}/${IMAGE_NAME}"
	fi
	if ! running; then
		[[ -f "${DIR}/id_ed25519" ]] || ssh-keygen -q -t ed25519 -N '' -C ega-e2e-vm -f "${DIR}/id_ed25519"
		rm -f "${DIR}/disk.qcow2"
		qemu-img create -q -f qcow2 -F qcow2 -b "${DIR}/${IMAGE_NAME}" "${DIR}/disk.qcow2" "${DISK_SIZE}"
		cat >"${DIR}/user-data" <<EOF
#cloud-config
users:
  - name: ega
    sudo: ALL=(ALL) NOPASSWD:ALL
    ssh_authorized_keys: ["$(cat "${DIR}/id_ed25519.pub")"]
packages: [podman, skopeo, make]
runcmd:
  - [systemctl, enable, --now, podman.socket]
EOF
		printf 'instance-id: ega-e2e-vm\nlocal-hostname: ega-e2e-vm\n' >"${DIR}/meta-data"
		genisoimage -quiet -output "${DIR}/seed.iso" -volid cidata -joliet -rock "${DIR}/user-data" "${DIR}/meta-data"
		qemu-system-x86_64 -machine q35,accel=kvm -cpu host -smp "${CPUS}" -m "${MEMORY_MB}" \
			-drive "file=${DIR}/disk.qcow2,if=virtio" -cdrom "${DIR}/seed.iso" \
			-netdev "user,id=net0,hostfwd=tcp:127.0.0.1:${PORT}-:22" -device virtio-net-pci,netdev=net0 \
			-display none -serial "file:${DIR}/console.log" -daemonize -pidfile "${DIR}/vm.pid"
	fi
	for _ in $(seq 1 60); do vm_ssh true 2>/dev/null && break; sleep 5; done
	vm_ssh 'sudo cloud-init status --wait >/dev/null && sudo test -S /run/podman/podman.sock' >&2 \
		|| { echo "local_vm: guest not ready; see ${DIR}/console.log" >&2; exit 1; }
	printf 'export SSH_REMOTE=%q SSH_OPTS=%q\n' "${SSH_REMOTE}" "${SSH_OPTS}"
}

down() {
	if running; then kill "$(cat "${DIR}/vm.pid")"; fi
	rm -f "${DIR}/vm.pid" "${DIR}/disk.qcow2" "${DIR}/seed.iso" "${DIR}/console.log"
}

case "${1:-}" in
up) up ;;
down) down ;;
*) echo "usage: $0 up|down" >&2; exit 2 ;;
esac
