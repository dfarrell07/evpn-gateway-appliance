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

mem() { n $A 'p=$(pidof frr-metrics); echo "mem=$(( $(systemctl show frr-metrics -p MemoryCurrent --value) / 1048576 ))MiB nr=$(systemctl show frr-metrics -p NRestarts --value) st=$(systemctl show frr-metrics -p ActiveState --value) fds=$(ls /proc/$p/fd | wc -l) thr=$(awk "/Threads/{print \$2}" /proc/$p/status) vtysh=$(pgrep -c vtysh) zombies=$(ps -eo stat=,comm= | grep -c "^Z.*vtysh")"'; }
gor() { n $A 'curl -sk --max-time 10 https://127.0.0.1:7573/metrics | grep -E "^(go_goroutines|process_open_fds|process_resident_memory_bytes) " | tr "\n" " "'; }
recover5() { # name: everything back within 5 min of clearing
	local t0=$SECONDS out al
	while (( SECONDS - t0 < 300 )); do out=$(scrape $A); al=$(alerts); [[ $out == http=200* && $out == *bgp=1* && $out == *bfd=1* && $out == *evpn=1* && $out == *sess=*:1* && $al == none ]] && { echo "$((SECONDS - t0))s"; return 0; }; sleep 10; done
	echo "FAIL(scrape: $out alerts: $al)"; return 1
}
log "=== G: rebased #528 (pin) checks"
for N in 20000 100000; do
log "=== V6 $N IPv6 unicast routes redistributed into the appliance BGP"
n $A "python3 -c 'import sys
for i in range($N): print(\"route add blackhole fd00:ea:%x:%x::/64\" % (i // 65536, i % 65536))' > /tmp/r6.batch && ip -6 -batch /tmp/r6.batch && vtysh -c 'conf t' -c 'router bgp 65044' -c 'address-family ipv6 unicast' -c 'redistribute kernel' >/dev/null; sleep 45; echo vrfs_json_bytes=\\$(vtysh -c 'show bgp vrfs json' | wc -c) old_vrf_all_json_bytes=\\$(vtysh -c 'show bgp vrf all json' | wc -c) ipv6_rib=\\$(vtysh -c 'show bgp ipv6 unicast summary json' | python3 -c 'import json,sys; print(json.load(sys.stdin).get(\"ribCount\"))')" | sed 's/^/[V6] /'
samples=""; for i in 1 2 3 4 5; do samples+="$(scrape $A | cut -d' ' -f1-5) | "; sleep 10; done
pk=$(n $A 'echo "peak=$(( $(systemctl show frr-metrics -p MemoryPeak --value) / 1048576 ))MiB"')
res V6-$N INFO "$samples $(mem) $pk prom-scrape-duration $(promq 'scrape_duration_seconds{job="frr-metrics"}')"
n $A 'vtysh -c "conf t" -c "router bgp 65044" -c "address-family ipv6 unicast" -c "no redistribute kernel" >/dev/null; sed -i "s/route add/route del/" /tmp/r6.batch; ip -6 -batch /tmp/r6.batch; sleep 20'
done
gq='increase(promhttp_metric_handler_errors_total[10m])'
# ---------- T3L: long vtysh hang, vtysh tied to the scrape (#528 8d5f3c9)
for d in bgpd zebra; do
	log "=== T3L $d SIGSTOP 420s"
	n $A "kill -STOP \$(pidof $d)"; t0=$SECONDS; codes=""; maxv=0; fired=0; vs=""
	while (( SECONDS - t0 < 420 )); do
		s=$(n $A 'c=$(curl -sk -o /tmp/m -w "%{http_code} %{time_total}" --max-time 15 https://127.0.0.1:7573/metrics); echo "http=${c% *} t=${c#* }s"')
		v=$(n $A 'pgrep -c vtysh'); (( v > maxv )) && maxv=$v; vs+="$v "
		up=$(promq 'up{job="frr-metrics"}'); al=$(alerts)
		[[ $al == *EGAFrrMetricsDown/firing* ]] && fired=1
		codes+="${s%% *} "
		log "t=$((SECONDS - t0))s curl[$s] vtysh=$v frr-metrics-rss=$(n $A 'ps -o rss= -p $(pidof frr-metrics) | tr -d " "')kB up[$up] alerts[$al]"
		sleep 25
	done
	n $A "kill -CONT \$(pidof $d)"; sleep 15
	v_after=$(n $A 'pgrep -c vtysh'); sleep 30; v_after2=$(n $A 'pgrep -c vtysh')
	rec=$(wait_all_ok $A 240)
	ok=PASS; [[ $fired == 1 && $codes != *http=5* && $v_after2 == 0 && $rec != FAIL* && $maxv -le 9 ]] || ok=FAIL
	res T3L-$d $ok "EGAFrrMetricsDown fired=$fired; no 5xx=$([[ $codes != *http=5* ]] && echo yes || echo no); vtysh samples while stopped: $vs(max $maxv); vtysh 15s after CONT=$v_after, 45s after=$v_after2; collectors back after $rec"
done
log "waiting 11m for EGAFrrMetricsGatherErrors' 10m window"
ge_seen=""; for i in $(seq 1 11); do sleep 60; al=$(alerts); [[ $al == *GatherErrors* ]] && ge_seen+="t=${i}m:$al "; done
res T3L-gather "$([[ -z $ge_seen ]] && echo PASS || echo FAIL)" "EGAFrrMetricsGatherErrors over 11m after recovery: ${ge_seen:-never pending or firing}; handler errors by cause now: $(promq "$gq")"
log "=== N1g session down + bgp collector alternating hang (30s) and fast failure, 10 min"
n $A 'cat > /tmp/vtysh.alt <<"W"
#!/bin/sh
case "$*" in *"show bgp vrf all"*)
  c=$(cat /tmp/alt.n 2>/dev/null || echo 0); echo $((c+1)) > /tmp/alt.n
  [ $((c % 2)) = 0 ] && exec sleep 30 || { echo "% simulated" >&2; exit 1; };;
esac
exec /tmp/vtysh.real "$@"
W
chmod 755 /tmp/vtysh.alt; [ -f /tmp/vtysh.real ] || cp /usr/bin/vtysh /tmp/vtysh.real; mount --bind /tmp/vtysh.alt /usr/bin/vtysh && echo alt-wrapped'
n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'neighbor 10.44.44.1 shutdown'"
gap=""; t0=$SECONDS
while (( SECONDS - t0 < 600 )); do sleep 30; al=$(alerts); c=$(promq 'count(ALERTS{alertstate="firing",severity="critical"})' | grep -oE '=[0-9]+$' | tr -d =)
	(( SECONDS - t0 > 240 )) && [[ -z $c || $c == 0 ]] && gap+="t=$((SECONDS - t0))s "
	log "N1g t=$((SECONDS - t0))s critical_firing=${c:-0} alerts=[$al] up=$(promq 'up{job="frr-metrics"}' | grep -oE '=[0-9]+$')"; done
n $A 'umount /usr/bin/vtysh; rm -f /tmp/alt.n; echo unwrapped'; n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'no neighbor 10.44.44.1 shutdown'"
r=$(recover5)
res N1g "$([[ -z $gap ]] && echo PASS || echo FAIL)" "no critical alert after 4m at: ${gap:-never}; recovered in $r"
log "=== stress: final"
for h in $A $I $W; do log "final $h: $(scrape $h)"; done
log "final $(mem) | $(gor) alerts: $(alerts)"
cleanup_stress
log "=== stress: done"; cat "$OUT/results.txt"
