#!/usr/bin/env bash
# Local-only CORENET-7504 hardening run (never pushed). Sourced by entrypoint_e2e.sh after the
# monitoring step, inside the CI container, with lab_dir, ssh_key, self_dir, EGA_EE_IMAGE and
# EGA_RUNTIME_SOCK set. Every test logs evidence and a RESULT line; nothing here fails the lane.
set +e -uo pipefail
OUT="${EGA_ARTIFACT_DIR:-/tmp/ega/artifact}/stress"
mkdir -p "$OUT"
exec > >(tee -a "$OUT/stress.log") 2>&1
A=172.20.20.11 I=172.20.20.12 W=172.20.20.14
SSHO=(-i "$ssh_key" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=10)
PR=(podman-remote --url "unix://${EGA_RUNTIME_SOCK}")
n() { local h=$1; shift; timeout 150 ssh "${SSHO[@]}" root@"$h" "$@"; }
log() { echo "[$(date +%T)] $*"; }
res() { echo "RESULT $1 $2 :: ${*:3}" | tee -a "$OUT/results.txt"; }

# One-line summary of a node's /metrics: HTTP code, time, per-collector success, sessions, series.
scrape() {
	n "$1" 'c=$(curl -sk -o /tmp/m -w "%{http_code} %{time_total}" --max-time 30 https://127.0.0.1:7573/metrics); echo "http=${c% *} t=${c#* }s $(grep -E "^frrk8s_scrape_success" /tmp/m | sed -E "s/frrk8s_scrape_success\{collector=\"([a-z]+)\"\} /\1=/" | tr "\n" " ")sess=[$(grep -E "^frrk8s_bgp_session_up" /tmp/m | sed -E "s/.*peer=\"([^\"]+)\".* ([0-9]+)$/\1:\2/" | tr "\n" " ")] nseries=$(grep -c "^frrk8s_" /tmp/m) evpn_series=$(grep -c "^frrk8s_evpn_" /tmp/m)"'
}
alerts() {
	n "$A" 'curl -s --max-time 10 127.0.0.1:19090/api/v1/alerts' | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception as e:
    print("prom-unreachable", e); sys.exit()
a = d["data"]["alerts"]
print(" ".join(sorted("%s/%s/%s" % (x["labels"]["alertname"], x["state"], x["labels"].get("peer", x["labels"].get("collector", x["labels"].get("vni", "")))) for x in a)) or "none")'
}
promq() {
	n "$A" "curl -s --max-time 10 -G 127.0.0.1:19090/api/v1/query --data-urlencode 'query=$1'" | python3 -c '
import json, sys
d = json.load(sys.stdin)
print(" ".join("%s=%s" % (",".join("%s:%s" % kv for kv in sorted(r["metric"].items()) if kv[0] not in ("job",)), r["value"][1]) for r in d["data"]["result"]) or "empty")'
}
ee() {
	local pb=$1; shift
	"${PR[@]}" run --rm --net=host --user 0 -v "${lab_dir}:${lab_dir}:Z" \
		-e ANSIBLE_HOST_KEY_CHECKING=False -e ANSIBLE_DISPLAY_OK_HOSTS=false -e ANSIBLE_DISPLAY_SKIPPED_HOSTS=false \
		-w "${lab_dir}" "$EGA_EE_IMAGE" \
		ansible-playbook -i "${lab_dir}/inventory/hosts.yml" "$pb" -u root --private-key "$ssh_key" "$@"
}
unit() { n "$1" "systemctl show -p ActiveState,SubState,UnitFileState,NRestarts --value $2 | tr '\n' ' '"; }
wait_all_ok() { # host timeout -> echoes seconds taken or FAIL
	local h=$1 t=$2 s=$SECONDS out
	while (( SECONDS - s < t )); do
		out=$(scrape "$h")
		if [[ $out == http=200* && $out != *=0\ * && $out != *:0\ * && $out == *bgp=1* ]]; then echo "$(( SECONDS - s ))s"; return 0; fi
		sleep 3
	done
	echo "FAIL($out)"; return 1
}
cleanup_stress() { "${PR[@]}" rm -f ega-prom >/dev/null 2>&1; }
trap cleanup_stress RETURN

log "=== stress: setup"
cat > "${lab_dir}/mon.yml" <<'EOF'
- name: Converge evpn_monitoring only
  hosts: "{{ target | default('onprem_appliances:cloud_infra:cloud_workload') }}"
  become: true
  gather_facts: true
  roles: [network.evpn_gateway.evpn_monitoring]
EOF
mkdir -p "${lab_dir}/prom/rules"
cp "${self_dir}"/../../monitoring/rules/*.yaml "${lab_dir}/prom/rules/"
cat > "${lab_dir}/prom/prometheus.yml" <<'EOF'
global: {scrape_interval: 10s, evaluation_interval: 10s, scrape_timeout: 10s}
rule_files: [/etc/prom/rules/*.yaml]
scrape_configs:
  - job_name: frr-metrics
    scheme: https
    tls_config: {insecure_skip_verify: true}
    static_configs: [{targets: ['127.0.0.1:7573']}]
  - job_name: node
    static_configs: [{targets: ['127.0.0.1:9100']}]
EOF
chmod -R a+rX "${lab_dir}/prom"
"${PR[@]}" rm -f ega-prom >/dev/null 2>&1
"${PR[@]}" run -d --name ega-prom --net container:clab-ega-evpn-appliance -v "${lab_dir}/prom:/etc/prom:ro,z" \
	quay.io/prometheus/prometheus:v3.5.0 --config.file=/etc/prom/prometheus.yml \
	--web.listen-address=127.0.0.1:19090 --storage.tsdb.path=/prometheus || log "prometheus start FAILED"
sleep 45
log "prom targets: $(promq up)"
for h in $A $I $W; do log "baseline $h: $(scrape $h)"; done
BASE_A=$(scrape $A); BASE_N=$(sed -E 's/.*nseries=([0-9]+).*/\1/' <<<"$BASE_A")
log "baseline alerts: $(alerts)"
n $A 'vtysh -c "show bgp summary json"' > "$OUT/a-bgp-summary.json"
n $A 'vtysh -c "show evpn vni json"' > "$OUT/a-evpn-vni.json"
n $A 'vtysh -c "show bgp neighbors json"' | python3 -c 'import json,sys; d=json.load(sys.stdin); print({k:(v.get("bgpTimerHoldTimeMsecs"),v.get("bgpTimerConfiguredHoldTimeMsecs"),v.get("bgpState")) for k,v in d.items()})' | sed 's/^/neighbors (hold ms, state): /'

mem() { n $A 'echo "cur=$(( $(systemctl show frr-metrics -p MemoryCurrent --value) / 1048576 ))MiB peak=$(( $(systemctl show frr-metrics -p MemoryPeak --value 2>/dev/null || echo 0) / 1048576 ))MiB nr=$(systemctl show frr-metrics -p NRestarts --value) state=$(systemctl show frr-metrics -p ActiveState --value)/$(systemctl show frr-metrics -p Result --value) vtysh=$(pgrep -c vtysh) tasks=$(systemctl show frr-metrics -p TasksCurrent --value)"'; }
hang() { # label seconds
	local label=$1 secs=$2 t0 maxcur=0 fired=0 m c
	log "=== M-$label: bgpd SIGSTOP ${secs}s; base $(mem)"
	n $A "kill -STOP \$(pidof bgpd)"; t0=$SECONDS
	while (( SECONDS - t0 < secs )); do
		sleep 30; m=$(mem); al=$(alerts); c=$(sed -E 's/.*cur=([0-9]+)MiB.*/\1/' <<<"$m"); (( c > maxcur )) && maxcur=$c
		[[ $al == *EGAFrrMetricsDown/firing* ]] && fired=1
		log "t=$((SECONDS - t0))s $m up[$(promq 'up{job="frr-metrics"}')] alerts[$al]"
	done
	local mend; mend=$(mem); n $A "kill -CONT \$(pidof bgpd)"; sleep 20
	local rec; rec=$(wait_all_ok $A 240); sleep 60; al=$(alerts); local mafter; mafter=$(mem)
	res M-$label "$([[ $fired == 1 && $maxcur -lt 200 && $mend == *state=active* && $al != *EGAFrrMetricsDown* && $rec != FAIL* ]] && echo PASS || echo FAIL)" "max memory.current ${maxcur}MiB (MemoryMax 256M); at end of hang: $mend; EGAFrrMetricsDown fired=$fired, alerts 80s after CONT: [$al]; collectors 1 after $rec; after: $mafter"
}
hang one-prometheus 720
log "adding a second Prometheus (HA pair) in the appliance netns"
"${PR[@]}" rm -f ega-prom2 >/dev/null 2>&1
"${PR[@]}" run -d --name ega-prom2 --net container:clab-ega-evpn-appliance -v "${lab_dir}/prom:/etc/prom:ro,z" \
	quay.io/prometheus/prometheus:v3.5.0 --config.file=/etc/prom/prometheus.yml \
	--web.listen-address=127.0.0.1:19091 --storage.tsdb.path=/prometheus >/dev/null || log "prom2 start FAILED"
sleep 60; log "prom2 up: $(n $A "curl -s -G 127.0.0.1:19091/api/v1/query --data-urlencode 'query=up' | head -c 300")"
hang ha-pair 720
"${PR[@]}" rm -f ega-prom2 >/dev/null 2>&1
log "=== stress: final"
for h in $A $I $W; do log "final $h: $(scrape $h)"; done
log "final alerts: $(alerts)"
cleanup_stress
log "=== stress: done"; cat "$OUT/results.txt"
