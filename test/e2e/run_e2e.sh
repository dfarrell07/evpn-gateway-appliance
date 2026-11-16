#!/usr/bin/env bash
# e2e lane entry point: the emulated EVPN end-to-end lane (containerlab + deploy.yml + health
# checks). Run both transports through run_remote.sh, the shared lane core.
# EGA_E2E_SCENARIOS is a whitespace-separated list (default: "wireguard ipsec").
# EGA_E2E_SCENARIO selects one scenario; an explicit EGA_TOPOLOGY alone retains
# the old single-topology invocation. Direct run_remote.sh calls also stay single-run.
# See test/e2e/README.md for the shared SSH/image environment.
set -euo pipefail
export EGA_ENTRYPOINT=entrypoint_e2e.sh
self_dir="$(cd "$(dirname "$0")" && pwd)"

# Preserve callers that already select their own topology without a scenario.
if [[ -n "${EGA_TOPOLOGY:-}" && -z "${EGA_E2E_SCENARIO:-}" && -z "${EGA_E2E_SCENARIOS:-}" ]]; then
	exec "${self_dir}/run_remote.sh" "$@"
fi

read -r -a scenarios <<< "${EGA_E2E_SCENARIO:-${EGA_E2E_SCENARIOS:-wireguard ipsec}}"
# Validate the whole list before starting the expensive build/deploy procedure.
for scenario in "${scenarios[@]}"; do
	case "$scenario" in
		wireguard | ipsec) ;;
		*) echo "run_e2e: unknown scenario: $scenario (expected wireguard or ipsec)" >&2; exit 1 ;;
	esac
done

for scenario in "${scenarios[@]}"; do
	case "$scenario" in
		wireguard) topology=evpn.clab.yml ;;
		ipsec) topology=evpn-ipsec.clab.yml ;;
	esac
	echo ">> e2e scenario: ${scenario}"
	EGA_E2E_SCENARIO="$scenario" EGA_TOPOLOGY="${EGA_TOPOLOGY:-$topology}" \
		"${self_dir}/run_remote.sh" "$@"
done
