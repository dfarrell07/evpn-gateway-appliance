#!/usr/bin/env bash
# In-container steps for the e2e lane. Runs inside the pinned CI image and
# executes every selected scenario in one provisioned runtime.
#
# EGA_SCENARIOS is a comma-separated list of scenario names. If it is empty,
# every definition under scenarios/ is run. EGA_STAGE may be used with one
# explicitly selected scenario for deploy/destroy inspection.
set -euo pipefail

self_dir="$(cd "$(dirname "$0")" && pwd)"
requested_scenarios="${EGA_SCENARIOS:-}"
stage="${EGA_STAGE:-full}"
case "$stage" in
	full) ;;
	deploy|destroy)
		if [[ -z "$requested_scenarios" || "$requested_scenarios" == *,* ]]; then
			echo "error: EGA_STAGE=$stage requires exactly one explicit EGA_SCENARIOS entry" >&2
			exit 2
		fi
		;;
	*) echo "error: unknown EGA_STAGE: $stage" >&2; exit 2 ;;
esac
if [ -z "$requested_scenarios" ]; then
	requested_scenarios="$(find "$self_dir/scenarios" -maxdepth 1 -type f -name '*.env' -printf '%f\n' \
		| sed 's/\.env$//' | sort | paste -sd, -)"
fi
if [ -z "$requested_scenarios" ]; then
	echo "error: no e2e scenario definitions found" >&2
	exit 2
fi

if [[ ! "$requested_scenarios" =~ ^[a-zA-Z0-9_-]+(,[a-zA-Z0-9_-]+)*$ ]]; then
	echo "error: EGA_SCENARIOS must be a comma-separated list of scenario names" >&2
	exit 2
fi
IFS=, read -ra scenario_entries <<< "$requested_scenarios"
for scenario_entry in "${scenario_entries[@]}"; do
	if [ ! -f "$self_dir/scenarios/$scenario_entry.env" ]; then
		echo "error: unknown e2e scenario: $scenario_entry" >&2
		exit 2
	fi
done

run_scenario() (
	set -euo pipefail
	local scenario="$1"
	local scenario_work="${EGA_WORK_DIR:-/tmp/ega/work}/$scenario"
	local scenario_file="${self_dir}/scenarios/${scenario}.env"

	# Scenario files are repository-controlled and contain only defaults.
	unset EGA_TOPOLOGY EGA_INVENTORY EGA_PLAYBOOKS
	# shellcheck disable=SC1090
	source "$scenario_file"
	: "${EGA_TOPOLOGY:?scenario did not define EGA_TOPOLOGY}"
	: "${EGA_INVENTORY:?scenario did not define EGA_INVENTORY}"
	: "${EGA_PLAYBOOKS:?scenario did not define EGA_PLAYBOOKS}"
	: "${EGA_NODE_IMAGE:?}"
	: "${EGA_RUNTIME_SOCK:?}"
	: "${EGA_EE_IMAGE:?}"

	export DOCKER_HOST="unix://${EGA_RUNTIME_SOCK}"
	export CONTAINERLAB_RUNTIME=podman
	local src_topo="${self_dir}/topology/${EGA_TOPOLOGY}"
	local lab_name="ega-${scenario}"
	local lab_dir="${scenario_work}/lab"
	mkdir -p "$lab_dir"
	local topo="${lab_dir}/${src_topo##*/}"
	# containerlab 0.81 uses the name from the topology when looking up
	# existing containers during destroy and reconfigure.
	sed "s/^name:.*/name: $lab_name/" "$src_topo" > "$topo"
	local ssh_key="${lab_dir}/ssh/id_ega"
	export EGA_SSH_PUBKEY="${ssh_key}.pub"
	cd "$lab_dir"

	if [ "$stage" = destroy ]; then
		echo ">> containerlab destroy: $topo"
		containerlab destroy --name "$lab_name" -t "$topo" --cleanup
		return
	fi

	mkdir -p "${lab_dir}/ssh"
	[ -f "$ssh_key" ] || ssh-keygen -t ed25519 -N '' -C ega-e2e -f "$ssh_key" >/dev/null
	chmod 644 "${ssh_key}.pub"
	trap '
		if [ "$stage" = deploy ]; then
			echo ">> stage=deploy; leaving lab up for inspection: $topo" >&2
		else
			containerlab destroy --name "$lab_name" -t "$topo" --cleanup || true
		fi
	' EXIT

	echo ">> containerlab deploy: $topo"
	EGA_NODE_IMAGE="$EGA_NODE_IMAGE" containerlab deploy --name "$lab_name" -t "$topo" --reconfigure
	export ANSIBLE_HOST_KEY_CHECKING=False
	local inv="${lab_dir}/clab-${lab_name}/ansible-inventory.yml"
	echo ">> waiting for SSH on all nodes"
	ansible -i "$inv" all -u root --private-key "$ssh_key" \
		-m ansible.builtin.wait_for_connection -a 'timeout=120'

	rm -rf "${lab_dir}/inventory"
	cp -r "${self_dir}/${EGA_INVENTORY}" "${lab_dir}/inventory"

	ee_playbook() {
		local pb="$1"
		echo ">> ansible-playbook ${pb} (via execution environment: $EGA_EE_IMAGE)"
		podman-remote --url "unix://${EGA_RUNTIME_SOCK}" run --rm --net=host --user 0 \
			-v "${lab_dir}:${lab_dir}:Z" \
			-e ANSIBLE_HOST_KEY_CHECKING=False \
			-w "${lab_dir}" \
			"$EGA_EE_IMAGE" \
			ansible-playbook -i "${lab_dir}/inventory/hosts.yml" \
				"$pb" -u root --private-key "$ssh_key"
	}

	read -r -a playbooks <<< "$EGA_PLAYBOOKS"
	for playbook in "${playbooks[@]}"; do
		ee_playbook "$playbook"
	done
	echo ">> scenario $scenario complete"
)

rc=0
artifact_root="${EGA_ARTIFACT_DIR:-/tmp/ega/artifact}"
for scenario_entry in "${scenario_entries[@]}"; do
	mkdir -p "$artifact_root/$scenario_entry"
done
# The subshell enables errexit. Calling it in an if/|| would disable errexit
# throughout the scenario, including failures from ansible-playbook.
set +e
for scenario_entry in "${scenario_entries[@]}"; do
	echo "========== e2e scenario: $scenario_entry =========="
	run_scenario "$scenario_entry" 2>&1 | tee "$artifact_root/$scenario_entry/run.log"
	case $? in
		0) ;;
		*) rc=1 ;;
	esac
done
exit "$rc"
