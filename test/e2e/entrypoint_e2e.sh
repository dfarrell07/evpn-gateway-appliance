#!/usr/bin/env bash
# In-container steps for the e2e lane. Runs INSIDE the pinned CI image (Dockerfile.ci),
# launched by run.sh with the host runtime socket mounted, so containerlab's node
# containers are siblings on the host runtime with the host kernel.
#
# Stages (EGA_STAGE):
#   full     deploy the fabric (containerlab + the collection's deploy.yml), validate, tear down.
#   deploy   same as full but leave the lab up for inspection.
#   destroy  tear down a lab left up by `deploy`.
set -euo pipefail

self_dir="$(cd "$(dirname "$0")" && pwd)"

# Select scenarios here, alongside their topology/inventory/playbook definitions.
# The recursive invocation runs one scenario and preserves the single-scenario
# interface used by the existing deploy/destroy stages.
if [ "${EGA_SCENARIO_RUN:-0}" != 1 ]; then
	requested_scenarios="${EGA_SCENARIOS:-}"
	if [ -z "$requested_scenarios" ]; then
		requested_scenarios="$(find "$self_dir/scenarios" -maxdepth 1 -type f -name '*.env' -printf '%f\n' \
			| sed 's/\.env$//' | sort | paste -sd, -)"
	fi
	if [ -z "$requested_scenarios" ]; then
		echo "error: no e2e scenario definitions found" >&2
		exit 2
	fi
	rc=0
	old_ifs="$IFS"
	IFS=,
	read -ra scenario_entries <<< "$requested_scenarios"
	IFS="$old_ifs"
	for entry in "${scenario_entries[@]}"; do
		scenario_name="${entry%%:*}"
		topology_override=""
		if [[ "$entry" == *:* ]]; then topology_override="${entry#*:}"; fi
		echo "========== e2e scenario: $scenario_name${topology_override:+ ($topology_override)} =========="
		EGA_SCENARIO_RUN=1 EGA_SCENARIOS="$scenario_name" EGA_SCENARIO="$scenario_name" \
			EGA_TOPOLOGY="$topology_override" \
			EGA_WORK_DIR="${EGA_WORK_DIR:-/tmp/ega/work}/$scenario_name" \
			EGA_ARTIFACT_DIR="${EGA_ARTIFACT_DIR:-/tmp/ega/artifact}/$scenario_name" \
			"$0" || rc=1
	done
	exit "$rc"
fi

stage="${EGA_STAGE:-full}"
scenario="${EGA_SCENARIO:-base}"
: "${EGA_NODE_IMAGE:?}"
: "${EGA_RUNTIME_SOCK:?}"
: "${EGA_EE_IMAGE:?}"
EGA_WORK_DIR="${EGA_WORK_DIR:-/tmp/ega/work}"

scenario_file="${self_dir}/scenarios/${scenario}.env"
if [ ! -f "$scenario_file" ]; then
	echo "error: unknown e2e scenario: $scenario (no $scenario_file)" >&2
	exit 2
fi
# Scenario definitions are repository-controlled and contain only defaults.
# shellcheck disable=SC1090
source "$scenario_file"
: "${EGA_TOPOLOGY:?scenario did not define EGA_TOPOLOGY}"
: "${EGA_INVENTORY:?scenario did not define EGA_INVENTORY}"
: "${EGA_PLAYBOOKS:?scenario did not define EGA_PLAYBOOKS}"

# containerlab talks to the mounted host socket; podman is its runtime.
export DOCKER_HOST="unix://${EGA_RUNTIME_SOCK}"
export CONTAINERLAB_RUNTIME="podman"

src_topo="${self_dir}/topology/${EGA_TOPOLOGY}"
lab_name="ega-${scenario}"

inventory_src="${self_dir}/${EGA_INVENTORY}"

# containerlab writes its lab dir (clab-<name>/) NEXT TO the topology file, and the repo
# is mounted read-only. Stage the topology into the writable work dir and deploy from
# there so clab has somewhere to write.
lab_dir="${EGA_WORK_DIR}/lab"
mkdir -p "$lab_dir"
cp "$src_topo" "$lab_dir/"
topo="${lab_dir}/$(basename "$src_topo")"
cd "$lab_dir"

if [ "$stage" = "destroy" ]; then
	echo ">> containerlab destroy: $topo"
	exec containerlab destroy --name "$lab_name" -t "$topo" --cleanup
fi

# ansible reaches the nodes over SSH, so generate an ephemeral keypair; the topology binds
# its public key into each node's root authorized_keys (the image has no cloud-init).
ssh_key="${lab_dir}/ssh/id_ega"
mkdir -p "${lab_dir}/ssh"
[ -f "$ssh_key" ] || ssh-keygen -t ed25519 -N '' -C ega-e2e -f "$ssh_key" >/dev/null
chmod 644 "${ssh_key}.pub"
export EGA_SSH_PUBKEY="${ssh_key}.pub"

# Tear the topology down on exit for `full`; leave it up for `deploy`. Do NOT `exec` past
# this point, or the trap is lost and the lab leaks.
# shellcheck disable=SC2329 # invoked through the EXIT trap below
cleanup() {
	if [ "$stage" = deploy ]; then
		echo ">> stage=deploy; leaving lab up for inspection: $topo" >&2
		return
	fi
	containerlab destroy --name "$lab_name" -t "$topo" --cleanup || true
}
trap cleanup EXIT

echo ">> containerlab deploy: $topo"
EGA_NODE_IMAGE="$EGA_NODE_IMAGE" containerlab deploy --name "$lab_name" -t "$topo" --reconfigure

# The nodes are still booting right after deploy (sshd starts only after host-key
# generation), so wait for it instead of racing the boot.
export ANSIBLE_HOST_KEY_CHECKING=False
inv="${lab_dir}/clab-${lab_name}/ansible-inventory.yml"
echo ">> waiting for SSH on all nodes"
ansible -i "$inv" all -u root --private-key "$ssh_key" \
	-m ansible.builtin.wait_for_connection -a 'timeout=120'

# Stage the e2e inventory into the work dir so the EE (launched below as a sibling via
# the host socket) can bind it: podman-remote resolves bind sources on the host, and run.sh
# mounts the work dir at the same path on the host and here. Remove any previous copy first:
# the work dir persists across runs, and `cp -r` into an existing dir would nest
# (inventory/inventory/) and silently reuse the stale inventory from an earlier run.
rm -rf "${lab_dir}/inventory"
cp -r "$inventory_src" "${lab_dir}/inventory"

# Run the collection's deploy.yml from the execution environment — the same artifact AAP
# runs. The EE carries the collection and its derived deps (wireguard-tools for the
# control-node key generation, netaddr for ansible.utils' ipaddr filters, boto3), so
# nothing is built, installed or pre-seeded here. It joins the host network to reach the
# nodes on the clab management network, and runs as root to read the (root-owned) key and
# inventory and write ansible's temp dirs.
# Run a collection playbook from the execution environment. The toolchain ships
# podman-remote (not a local podman): launch the EE as a sibling on the host runtime
# through the same mounted socket containerlab uses.
ee_playbook() {
	local pb="$1"
	echo ">> ansible-playbook ${pb} (via execution environment: $EGA_EE_IMAGE)"
	podman-remote --url "unix://${EGA_RUNTIME_SOCK}" run --rm --net=host --user 0 \
		-v "${lab_dir}:${lab_dir}:Z" \
		-e ANSIBLE_HOST_KEY_CHECKING=False \
		-w "${lab_dir}" \
		"$EGA_EE_IMAGE" \
		ansible-playbook -i "${lab_dir}/inventory/hosts.yml" \
			"$pb" \
			-u root --private-key "$ssh_key"
}

# Each scenario owns its playbook sequence. The multihoming sequence sets up its
# emulated relay, invokes the collection's deploy playbook for the workload and
# both appliances, then runs scenario-specific assertions.
read -r -a playbooks <<< "$EGA_PLAYBOOKS"
for playbook in "${playbooks[@]}"; do
	ee_playbook "$playbook"
done

echo ">> deploy + simulated-host health checks complete"
exit 0
