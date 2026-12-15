#!/usr/bin/env bash
# In-container steps for the e2e lane. Runs INSIDE the pinned CI image (Dockerfile.ci),
# launched by run.sh with the host runtime socket mounted, so containerlab's node
# containers are siblings on the host runtime with the host kernel.
#
# EGA_SCENARIOS selects comma-separated names under scenarios/ (default: all *.env files except opt-in ones).
# Each scenario gets its own lab, work directory and artifact directory.
# Stages (EGA_STAGE); deploy/destroy require one explicit EGA_SCENARIOS name:
#   full     deploy the fabric (containerlab + the collection's deploy.yml), validate, tear down.
#   deploy   same as full but leave the lab up for inspection.
#   destroy  tear down the lab left up by `deploy`.
# EGA_REPEAT (full stage only, default 1, at most 999) runs each scenario's playbook sequence
# that many times in the same lab, so a sequence that ends in teardown redeploys after it each
# time. Only a sequence that ends in teardown_check (the scenario's or the caller's EGA_PLAYBOOKS)
# accepts a repeat; every selected scenario is checked first, so an unsupported one exits 2
# before any scenario runs.
set -euo pipefail

self_dir="$(cd "$(dirname "$0")" && pwd)"
stage="${EGA_STAGE:-full}"
: "${EGA_NODE_IMAGE:?}"
: "${EGA_RUNTIME_SOCK:?}"
: "${EGA_EE_IMAGE:?}"
EGA_WORK_DIR="${EGA_WORK_DIR:-/tmp/ega/work}"
EGA_ARTIFACT_DIR="${EGA_ARTIFACT_DIR:-/tmp/ega/artifact}"

case "$stage" in
	full | deploy | destroy) ;;
	*)
		echo "error: unknown EGA_STAGE: $stage" >&2
		exit 2
		;;
esac
repeat="${EGA_REPEAT:-1}"
if [[ ! "$repeat" =~ ^[1-9][0-9]{0,2}$ ]]; then
	echo "error: EGA_REPEAT must be an integer from 1 to 999" >&2
	exit 2
fi
if [ "$repeat" != 1 ] && [ "$stage" != full ]; then
	echo "error: EGA_REPEAT needs EGA_STAGE=full" >&2
	exit 2
fi

# containerlab talks to the mounted host socket; podman is its runtime.
export DOCKER_HOST="unix://${EGA_RUNTIME_SOCK}"
export CONTAINERLAB_RUNTIME="podman"

# Run a collection playbook from the execution environment, the same artifact AAP runs.
# Launch it as a sibling on the host runtime through the mounted socket. run.sh mounts
# the work dir at the same path here and on the host so the EE can bind the staged files.
ee_playbook() {
	local pb="$1"
	echo ">> ansible-playbook ${pb} (via execution environment: $EGA_EE_IMAGE)"
	podman-remote --url "unix://${EGA_RUNTIME_SOCK}" run --rm --net=host --user 0 \
		-v "${EGA_WORK_DIR}:${EGA_WORK_DIR}:Z" \
		-e ANSIBLE_HOST_KEY_CHECKING=False \
		-e ANSIBLE_HOST_PATTERN_MISMATCH=error \
		-e "KUBECONFIG=${EGA_WORK_DIR}/kubeconfig" \
		-e EGA_RELOAD_ROUNDS -e EGA_RELOAD_LOAD \
		-w "${lab_dir}" \
		"$EGA_EE_IMAGE" \
		ansible-playbook -i "${lab_dir}/inventory/hosts.yml" \
			"$pb" \
			-u root --private-key "$ssh_key" 2>&1 | "${self_dir}/redact_secrets.sh" | tee -a "${lab_dir}/ansible.log"
}

# Fail when key material appeared. The playbook output and the diagnostics pass through
# redact_secrets.sh before they are printed or written, so a hit is normally its marker; the
# raw patterns catch anything that bypassed it. grep -l names the file without printing the secret.
# shellcheck disable=SC2329 # called by the scenario EXIT trap
scan_for_secrets() {
	local grep_rc=0
	grep -rlE 'EGA_SECRET_REDACTED|TEST_ONLY_EGA_IPSEC|BEGIN [A-Z ]*PRIVATE KEY|(PrivateKey|PresharedKey) *=' "$@" >&2 || grep_rc=$?
	case "$grep_rc" in
		1) return 0 ;;
		0) echo "error: a pre-shared or private key appeared in the output (redacted) or the files above" >&2 ;;
		*) echo "error: secret scan failed (grep exit $grep_rc)" >&2 ;;
	esac
	return 1
}

# A subshell keeps scenario defaults, exports, cwd and the EXIT trap from leaking into
# the next scenario. Enable errexit here even though the caller collects each exit status.
run_scenario() (
	set -e
	scenario="$1"
	scenario_file="${self_dir}/scenarios/${scenario}.env"
	if [ ! -f "$scenario_file" ]; then
		echo "error: unknown e2e scenario: $scenario (no $scenario_file)" >&2
		exit 2
	fi
	# Topology selection and any kubeconfig belong to the scenario, not the caller's environment.
	unset EGA_TOPOLOGY
	# Scenario definitions are repository-controlled.
	required_groups=()
	required_results=()
	# An EGA_PLAYBOOKS from the caller runs other playbooks, so their results are not required.
	caller_playbooks="${EGA_PLAYBOOKS:-}"
	# shellcheck disable=SC1090
	source "$scenario_file"
	: "${EGA_TOPOLOGY:?scenario did not define EGA_TOPOLOGY}"
	: "${EGA_INVENTORY:?scenario did not define EGA_INVENTORY}"
	: "${EGA_PLAYBOOKS:?scenario did not define EGA_PLAYBOOKS}"
	: "${required_results[0]:?scenario did not define required_results}"
	# Each entry is playbook=result[,result]; a bare marker would never match its playbook, and an empty
	# playbook or result would check nothing.
	for entry in "${required_results[@]}"; do
		if [[ ! "$entry" =~ ^[^=,[:space:]]+=[^=,[:space:]]+(,[^=,[:space:]]+)*$ ]]; then
			echo "error: scenario $scenario: required_results entry '$entry' is not playbook=result[,result]" >&2
			exit 1
		fi
	done
	# A scenario that sets EGA_PLAYBOOKS itself ignores the caller's, so its results stay required.
	[ "$caller_playbooks" = "$EGA_PLAYBOOKS" ] || caller_playbooks=""
	# Each scenario owns its ordered setup, deploy and validation playbooks.
	read -r -a playbooks <<< "$EGA_PLAYBOOKS"
	: "${playbooks[0]:?scenario lists no playbooks}"
	export EGA_WORK_DIR="${EGA_WORK_DIR}/${scenario}"
	export EGA_ARTIFACT_DIR="${EGA_ARTIFACT_DIR}/${scenario}"

	src_topo="${self_dir}/topology/${EGA_TOPOLOGY}"
	inventory_src="${self_dir}/${EGA_INVENTORY}"
	lab_name="ega-${scenario}"
	# The kind cluster name is scenario-derived: destroy re-derives it from the selected scenario, so it survives a wiped work dir.
	kind_cluster="ega-${scenario}"
	# An ega-kind-br node means the topology attaches to the kind network, so
	# the cluster must exist before the clab deploy.
	needs_kind="$(yq '.topology.nodes.ega-kind-br != null' "$src_topo")"

	# containerlab writes clab-<name>/ next to its topology. Stage it out of the read-only
	# repo, with a distinct name and directory for each scenario (also for deploy/destroy).
	lab_dir="${EGA_WORK_DIR}/lab"
	mkdir -p "$lab_dir" "$EGA_ARTIFACT_DIR"
	# Copy the whole topology directory: topologies bind files that sit beside them.
	cp -r "${self_dir}/topology/." "$lab_dir/"
	topo="${lab_dir}/$(basename "$src_topo")"
	# Topologies are reused across scenarios, so the scenario owns the lab name.
	# Write it into the staged topology: containerlab destroy ignores --name and
	# uses the topology file's name.
	yq -i ".name = \"${lab_name}\"" "$topo"
	cd "$lab_dir"

	# Share teardown between explicit destroy and the per-scenario EXIT trap.
	cleanup() {
		if (( ${1:-0} != 0 )); then
			timeout -k 2 90 bash "${self_dir}/collect_diagnostics.sh" "$topo" "$lab_name" ||
				echo "warning: incomplete $scenario diagnostics" >&2
		fi
		if [ "$stage" = deploy ]; then
			echo ">> stage=deploy; leaving lab up for inspection: $topo" >&2
			return
		fi
		# Attempt both teardown steps regardless of the first one's outcome, and keep
		# any original failure: the EXIT trap runs this best-effort, while an explicit
		# destroy fails the lane on teardown errors. Explicit destroy deletes the
		# cluster by name; the trap passes "auto" so it only removes what this run
		# created (fresh marker), not a leftover lab from an earlier run.
		# cleanup_rc must not collide with the trap's rc (the scenario status).
		cleanup_rc=0
		echo ">> containerlab destroy: $topo"
		containerlab destroy -t "$topo" --cleanup || cleanup_rc=$?
		if [ "${needs_kind:-}" = "true" ]; then
			cleanup_mode="manual"
			[ "$stage" = destroy ] || cleanup_mode=auto
			"${self_dir}/kind/setup-cluster.sh" teardown "${EGA_WORK_DIR}" "${kind_cluster}" "$cleanup_mode" || cleanup_rc=$?
		fi
		return "$cleanup_rc"
	}
	if [ "$stage" = destroy ]; then
		cleanup
		exit 0
	fi
	# A passing rerun must not publish an earlier failure's diagnostics.
	rm -f -- "${EGA_ARTIFACT_DIR}"/*.log

	# Ansible skips a play with no matching hosts and still exits successfully.
	# Every scenario drives an appliance, including one that declares no groups of its own.
	: "${required_groups[0]:=onprem_appliances}"
	for group in "${required_groups[@]}"; do
		ansible -i "${inventory_src}/hosts.yml" localhost -m ansible.builtin.assert \
			-a "that=\"groups.get('$group', []) | length > 0\" fail_msg=\"inventory group $group has no hosts\""
	done

	# Cleanup preserves the scenario's status when it failed; a cleanup failure
	# after a successful scenario fails the scenario. On every exit, including a
	# failed task, a test pre-shared key (inventory/ipsec) or a private key in the
	# playbook output or the failure diagnostics fails the scenario (CORENET-7500 AC2). Both
	# are redacted before they are published; the scan makes the redaction fail the scenario.
	: >"${lab_dir}/ansible.log"
	# shellcheck disable=SC2329 # invoked through the EXIT trap below
	on_exit() {
		local rc=$?
		cleanup "$rc" || [ "$rc" -ne 0 ] || rc=1
		# Both paths were created above. A missing or unreadable path fails the scan.
		scan_for_secrets "${lab_dir}/ansible.log" "$EGA_ARTIFACT_DIR" || rc=1
		exit "$rc"
	}
	trap on_exit EXIT

	# ansible reaches nodes over SSH; bind an ephemeral public key into each node.
	ssh_key="${lab_dir}/ssh/id_ega"
	mkdir -p "${lab_dir}/ssh"
	[ -f "$ssh_key" ] || ssh-keygen -t ed25519 -N '' -C ega-e2e -f "$ssh_key" >/dev/null
	chmod 644 "${ssh_key}.pub"
	export EGA_SSH_PUBKEY="${ssh_key}.pub"

	if [ "$needs_kind" = "true" ]; then
		# Fully configured kind cluster; its kubeconfig feeds the peer discovery.
		# FIXME: To be removed: do not overload e2e orchestration with test fixtures.
		relay_ips="$(yq -e -r '[.all.children.cloud_infra.hosts[].private_ip] | join(" ")' "${inventory_src}/hosts.yml")"
		"${self_dir}/kind/setup-cluster.sh" setup "${EGA_WORK_DIR}" "$kind_cluster" "$relay_ips"
	fi

	echo ">> containerlab deploy: $topo"
	EGA_NODE_IMAGE="$EGA_NODE_IMAGE" containerlab deploy -t "$topo" --reconfigure

	# sshd starts only after host-key generation; wait rather than racing the boot.
	export ANSIBLE_HOST_KEY_CHECKING=False
	inv="${lab_dir}/clab-${lab_name}/ansible-inventory.yml"
	echo ">> waiting for SSH on all nodes"
	# The generated inventory also lists bridge nodes, which have no SSH daemon.
	ansible -i "$inv" linux -u root --private-key "$ssh_key" \
		-m ansible.builtin.wait_for_connection -a 'timeout=120'

	# Remove the old copy first: cp -r into an existing inventory would nest it and
	# silently reuse stale files when the work dir persists across runs. -L copies the
	# files that a scenario inventory symlinks from another one.
	rm -rf "${lab_dir}/inventory"
	cp -rL "$inventory_src" "${lab_dir}/inventory"

	for ((pass = 1; pass <= repeat; pass++)); do
		[ "$repeat" = 1 ] || echo ">> scenario ${scenario}: pass ${pass} of ${repeat}"
		next_result=0
		for playbook in "${playbooks[@]}"; do
			# deploy leaves the lab up for inspection, so it skips the product teardown and its checks.
			if [ "$stage" = deploy ] && [[ "$playbook" == *.teardown || "$playbook" == *.teardown_check ]]; then
				echo ">> stage=deploy; skipping ${playbook}"
				continue
			fi
			log_start=$(wc -l < "${lab_dir}/ansible.log")
			if [ "$playbook" = network.evpn_gateway_test.live_alerts ]; then
				# The EE writes the suite here. A skipped play must not reuse an older capture.
				rm -f "${lab_dir}/live-alerts.yml" "${lab_dir}/frr-alerts.yaml"
				ee_playbook "$playbook"
				# Keep the capture, so a failure can be replayed without another lab.
				cp "${lab_dir}/live-alerts.yml" "${lab_dir}/frr-alerts.yaml" "$EGA_ARTIFACT_DIR/"
				promtool test rules "${lab_dir}/live-alerts.yml"
				# The replay is the assertion, so the required result is recorded only after it passes.
				echo "EGA_RESULT=live-alerts" | tee -a "${lab_dir}/ansible.log"
			else
				ee_playbook "$playbook"
			fi
			expected="${required_results[next_result]:-}"
			if [ "$stage" = full ] && [ -z "$caller_playbooks" ] && [ "${expected%%=*}" = "$playbook" ]; then
				IFS=, read -r -a markers <<< "${expected#*=}"
				for result in "${markers[@]}"; do
					if ! tail -n "+$((log_start + 1))" "${lab_dir}/ansible.log" | grep -E "EGA_RESULT=${result}\"?\$" >/dev/null; then
						echo "error: scenario $scenario: $playbook did not report $result in pass $pass of $repeat" >&2
						exit 1
					fi
				done
				next_result=$((next_result + 1))
			fi
		done
		if [ "$stage" = full ] && [ -z "$caller_playbooks" ] && (( next_result < ${#required_results[@]} )); then
			echo "error: scenario $scenario: missing required invocation ${required_results[next_result]} in pass $pass of $repeat" >&2
			exit 1
		fi
	done
	echo ">> scenario ${scenario} complete"
)

if [ -n "${EGA_SCENARIOS:-}" ]; then
	# Names become path components and lab names, so reject empty entries and paths.
	if [[ ! "$EGA_SCENARIOS" =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]*(,[a-zA-Z0-9][a-zA-Z0-9_-]*)*$ ]]; then
		echo "error: EGA_SCENARIOS must be comma-separated scenario names" >&2
		exit 2
	fi
	IFS=, read -r -a scenarios <<< "$EGA_SCENARIOS"
else
	shopt -s nullglob
	scenarios=()
	for scenario_file in "${self_dir}/scenarios/"*.env; do
		# A stress scenario that is too long or too load-sensitive for every run sets EGA_OPT_IN=1
		# and runs only when named in EGA_SCENARIOS.
		! grep -q '^EGA_OPT_IN=1$' "$scenario_file" || continue
		scenario="${scenario_file##*/}"
		scenarios+=("${scenario%.env}")
	done
fi
if [ "${#scenarios[@]}" -eq 0 ]; then
	echo "error: no e2e scenario definitions found" >&2
	exit 2
fi
if [[ "$stage" != full && ( -z "${EGA_SCENARIOS:-}" || "${#scenarios[@]}" -ne 1 ) ]]; then
	echo "error: EGA_STAGE=$stage requires exactly one explicit scenario in EGA_SCENARIOS" >&2
	exit 2
fi

# The last playbook a scenario would run: its own list, or the caller's when it sets none.
scenario_last_playbook() (
	# shellcheck disable=SC1090
	source "${self_dir}/scenarios/${1}.env"
	read -r -a listed <<< "${EGA_PLAYBOOKS:-}"
	[ "${#listed[@]}" -eq 0 ] || echo "${listed[-1]}"
)
# A repeat redeploys from scratch, so each pass must end with the lab torn down. Check every
# selected scenario before any runs, so a later one cannot fail after an earlier one used the lab.
if [ "$repeat" != 1 ]; then
	for scenario in "${scenarios[@]}"; do
		if [ ! -f "${self_dir}/scenarios/${scenario}.env" ]; then
			echo "error: unknown e2e scenario: $scenario (no ${self_dir}/scenarios/${scenario}.env)" >&2
			exit 2
		fi
		last_playbook="$(scenario_last_playbook "$scenario")"
		if [[ "$last_playbook" != *.teardown_check ]]; then
			echo "error: EGA_REPEAT needs playbooks that end in teardown_check; $scenario's do not" >&2
			exit 2
		fi
	done
fi

rc=0
for scenario in "${scenarios[@]}"; do
	echo "========== e2e scenario: $scenario =========="
	# Do not use `if run_scenario` or `run_scenario || ...`: Bash disables errexit
	# throughout functions in those contexts, masking failed deploys and playbooks.
	set +e
	run_scenario "$scenario"
	scenario_rc=$?
	set -e
	if [ "$scenario_rc" -ne 0 ]; then
		echo "error: scenario $scenario failed (exit $scenario_rc)" >&2
		rc=1
	fi
done
exit "$rc"
