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
ee mon.yml -e target=onprem_appliances > "$OUT/mon-probe-install.log" 2>&1; log "probe reinstall rc=$?"; sleep 60
TF=/var/lib/node_exporter/textfile
probe() { n $A "grep -h '^ega_path_probe_success' $TF/ega-path-probe.prom 2>/dev/null | tr '\n' ' '; echo age=\$(( \$(date +%s) - \$(stat -c %Y $TF/ega-path-probe.prom 2>/dev/null || echo 0) ))s"; }
recover5() { # name: everything back within 5 min of clearing
	local t0=$SECONDS out al
	while (( SECONDS - t0 < 300 )); do out=$(scrape $A); al=$(alerts); [[ $out == http=200* && $out == *bgp=1* && $out == *bfd=1* && $out == *evpn=1* && $out == *sess=*:1* && $al == none ]] && { echo "$((SECONDS - t0))s"; return 0; }; sleep 10; done
	echo "FAIL(scrape: $out alerts: $al)"; return 1
}
watch() { # seconds label -> logs mem/alerts every 60s, echoes max vtysh and alert names seen
	local s=$1 t0=$SECONDS mv=0 seen="" m al v
	while (( SECONDS - t0 < s )); do sleep 60; m=$(mem); al=$(alerts); v=$(sed -E 's/.*vtysh=([0-9]+).*/\1/' <<<"$m"); (( v > mv )) && mv=$v
		for x in $al; do [[ " $seen " == *" ${x%%/*} "* ]] || seen+="${x%%/*} "; done
		log "$2 t=$((SECONDS - t0))s $m | alerts=[$al]"; done
	echo "maxvtysh=$mv alerts_seen=[${seen:-none}]"
}
log "=== N1a bgpd SIGSTOP + 50 cancelling clients/s, 15 min"
n $A "nohup sh -c 'end=\$((\$(date +%s)+900)); while [ \$(date +%s) -lt \$end ]; do for i in \$(seq 50); do curl -sk -o /dev/null --max-time 0.\$((RANDOM % 5 + 1)) https://127.0.0.1:7573/metrics & done; wait; sleep 1; done' >/dev/null 2>&1 &"
n $A 'kill -STOP $(pidof bgpd)'; w=$(watch 900 N1a); n $A 'kill -CONT $(pidof bgpd)'; sleep 5; r=$(recover5)
res N1a "$([[ $r != FAIL* && $(mem) == *zombies=0* ]] && echo PASS || echo FAIL)" "$w; recovered in $r; after: $(mem) | $(gor)"
log "=== N1b zebra SIGSTOP + restart frr-metrics during it, 15 min"
n $A 'kill -STOP $(pidof zebra)'; sleep 300; n $A 'systemctl restart frr-metrics'; sleep 5; mid="restart during hang: $(unit $A frr-metrics.service) $(mem)"; w=$(watch 595 N1b); n $A 'kill -CONT $(pidof zebra)'; sleep 5; r=$(recover5)
res N1b "$([[ $r != FAIL* ]] && echo PASS || echo FAIL)" "$mid; $w; recovered in $r; after: $(mem)"
log "=== N1c frr restart every 30s for 10 min + VNI churn"
vni_con=$(n $A "nmcli -g GENERAL.CONNECTION dev show \$(vtysh -c 'show evpn vni json' | python3 -c 'import json,sys; d=json.load(sys.stdin); print(sorted(v[\"vxlanIf\"] for v in d.values() if v[\"type\"]==\"L2\")[-1])')")
t0=$SECONDS; i=0; codes=""
while (( SECONDS - t0 < 600 )); do n $A 'systemctl restart frr'; i=$((i+1)); (( i % 4 == 0 )) && n $A "nmcli con down '$vni_con'" >/dev/null; (( i % 4 == 2 )) && n $A "nmcli con up '$vni_con'" >/dev/null; sleep 15; codes+="$(scrape $A | cut -d' ' -f1) "; sleep 15; done
n $A "nmcli con up '$vni_con'" >/dev/null 2>&1; al_end=$(alerts); r=$(recover5)
res N1c "$([[ $r != FAIL* && $codes != *http=5* ]] && echo PASS || echo FAIL)" "$i frr restarts; scrape codes: $(tr ' ' '\n' <<<"$codes" | sort | uniq -c | tr '\n' ' '); alerts at end of loop: $al_end; recovered in $r; frr-metrics $(unit $A frr-metrics.service) $(mem)"
log "=== N1d memory squeeze to ~200 MiB free for 15 min"
free0=$(n $A "awk '/MemAvailable/{print int(\$2/1024)}' /proc/meminfo"); eat=$(( free0 - 200 )); log "MemAvailable ${free0} MiB, eating ${eat} MiB"
n $A "nohup systemd-run --unit=ega-squeeze -p MemoryMax=infinity python3 -c 'import time; a=bytearray($eat*1048576); [a.__setitem__(i,1) for i in range(0,len(a),4096)]; time.sleep(900)' >/dev/null 2>&1 &"
w=$(watch 900 N1d); n $A 'systemctl stop ega-squeeze 2>/dev/null; systemctl reset-failed ega-squeeze 2>/dev/null'; r=$(recover5)
oom=$(n $A 'journalctl --no-pager -o cat --since "-20 min" | grep -ciE "out of memory|oom-kill"')
res N1d "$([[ $r != FAIL* ]] && echo PASS || echo FAIL)" "$w; kernel/systemd OOM lines in 20m: $oom; frr-metrics $(unit $A frr-metrics.service); recovered in $r; after: $(mem)"
log "=== N1e textfile filesystem full (64k tmpfs, filled) + probe, 10 min"
n $A "mount -t tmpfs -o size=64k tmpfs $TF && cp /dev/zero $TF/fill 2>/dev/null; df -k $TF | tail -1"
pw=""; for i in $(seq 1 20); do sleep 30; pw+="[$(probe)] "; done; al=$(alerts)
n $A "umount $TF"; sleep 120; pa=$(probe); r=$(recover5)
res N1e "$([[ $al == *EGAEvpnPathProbeUnavailable* && $pw != *"} 1 "* && $pa == *"} 1"* ]] && echo PASS || echo FAIL)" "alerts at 10m: $al; probe while full (should never be 1): $(tail -c 300 <<<"$pw"); after umount: $pa; recovered in $r"
log "=== N5 hostile vtysh output (wrapper), promtool check metrics on every response"
n $A 'cp /usr/bin/vtysh /tmp/vtysh.real && cat > /tmp/vtysh.wrap <<"W"
#!/bin/sh
m=$(cat /tmp/vtysh.mode 2>/dev/null); pat=$(cat /tmp/vtysh.pat 2>/dev/null)
case "$*" in *"$pat"*) [ -n "$m" ] && { cat "/tmp/nasty/$m"; exit 0; };; esac
exec /tmp/vtysh.real "$@"
W
chmod 755 /tmp/vtysh.wrap && mkdir -p /tmp/nasty && cd /tmp/nasty && python3 - <<"P"
import json
w = lambda n, s: open(n, "wb").write(s if isinstance(s, bytes) else s.encode())
w("nest", "[" * 10000 + "]" * 10000)
w("bigstr", json.dumps({"x": "a" * 1048576}))
w("nan", "{\"10100\":{\"vni\":NaN,\"type\":\"L2\",\"tenantVrf\":\"v\",\"vxlanIf\":\"x\",\"numMacs\":Infinity,\"numArpNd\":1e309,\"numRemoteVteps\":1}}")
w("neg", "{\"10100\":{\"vni\":10100,\"type\":\"L2\",\"tenantVrf\":\"v\",\"vxlanIf\":\"x\",\"numMacs\":-5,\"numArpNd\":18446744073709551616,\"numRemoteVteps\":-1}}")
w("dup", "{\"10100\":{\"vni\":10100,\"type\":\"L2\",\"type\":\"L3\",\"tenantVrf\":\"v\",\"vxlanIf\":\"x\",\"numMacs\":1,\"numArpNd\":1,\"numRemoteVteps\":1}}")
w("nonutf8", b"{\"10100\":{\"vni\":10100,\"type\":\"L2\",\"tenantVrf\":\"v" + bytes([255, 254]) + b"\",\"vxlanIf\":\"x" + bytes([195, 40]) + b"\",\"numMacs\":1,\"numArpNd\":1,\"numRemoteVteps\":1}}")
w("vni0", "{\"0\":{\"vni\":0,\"type\":\"L2\",\"tenantVrf\":\"v\",\"vxlanIf\":\"x\",\"numMacs\":1,\"numArpNd\":1,\"numRemoteVteps\":1},\"4294967296\":{\"vni\":4294967296,\"type\":\"L2\",\"tenantVrf\":\"v\",\"vxlanIf\":\"y\",\"numMacs\":1,\"numArpNd\":1,\"numRemoteVteps\":1}}")
w("labels", json.dumps({"10100": {"vni": 10100, "type": "L2", "tenantVrf": "v\"}\n bad{x=\"1", "vxlanIf": "a\\b\nc", "numMacs": 1, "numArpNd": 1, "numRemoteVteps": 1}}))
P
mount --bind /tmp/vtysh.wrap /usr/bin/vtysh && echo wrapped'
n $A "printf '%s' \"\$(vtysh -c 'show bgp neighbors json')\"" > "$OUT/neigh-real.json"
python3 - "$OUT/neigh-real.json" "$OUT" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); k = next(iter(d)); out = sys.argv[2]
def w(n, s): open(f"{out}/nb-{n}", "w").write(s)
q = dict(d); q['10.0.0.9"} 1\nfrrk8s_fake{a="'] = d[k]; w("peerquote", json.dumps(q))
q = json.loads(json.dumps(d)); q[k]["addressFamilyInfo"] = {"l2VpnEvpn": {"acceptedPrefixCounter": -3, "sentPrefixCounter": 1e309}}; w("negcount", json.dumps(q).replace("Infinity", "1e309"))
PY
for f in peerquote negcount; do "${PR[@]}" cp "$OUT/nb-$f" clab-ega-evpn-appliance:/tmp/nasty/nb-$f 2>/dev/null || n $A "cat > /tmp/nasty/nb-$f" < "$OUT/nb-$f"; done
for case in nest:"show evpn vni" bigstr:"show evpn vni" nan:"show evpn vni" neg:"show evpn vni" dup:"show evpn vni" nonutf8:"show evpn vni" vni0:"show evpn vni" labels:"show evpn vni" nb-peerquote:"show bgp neighbors" nb-negcount:"show bgp neighbors" nest:"show bgp vrf all" nest:"show bfd"; do
	m=${case%%:*} p=${case#*:}
	n $A "echo $m > /tmp/vtysh.mode; echo '$p' > /tmp/vtysh.pat"; sleep 12
	n $A 'curl -sk --max-time 20 -o /tmp/n.out -w "%{http_code}" https://127.0.0.1:7573/metrics' > "$OUT/n5.code"; code=$(cat "$OUT/n5.code")
	n $A 'cat /tmp/n.out' > "$OUT/n5-$m.out"
	pc=$("${PR[@]}" exec -i ega-prom promtool check metrics < "$OUT/n5-$m.out" 2>&1 | grep -viE 'counter metrics should have "_total"|no help text|lint' | head -3 | tr '\n' ' ')
	ss=$(grep -E '^frrk8s_scrape_success' "$OUT/n5-$m.out" | sed -E 's/frrk8s_scrape_success\{collector="([a-z]+)"\} /\1=/' | tr '\n' ' ')
	ev=$(grep -c '^frrk8s_evpn_' "$OUT/n5-$m.out"); fk=$(grep -c '^frrk8s_fake' "$OUT/n5-$m.out")
	res "N5-$m-${p// /_}" "$([[ $code == 200 && -z $pc && $fk == 0 ]] && echo PASS || echo FAIL)" "http=$code success: $ss evpn_series=$ev injected_series=$fk promtool: ${pc:-clean}; $(mem)"
done
n $A 'rm -f /tmp/vtysh.mode; umount /usr/bin/vtysh && echo unwrapped'; sleep 15
res N5-end "$([[ $(scrape $A) == *bgp=1* ]] && echo PASS || echo FAIL)" "after unwrap: $(scrape $A | cut -d' ' -f1-5) $(mem)"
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
log "=== N1f clock jumps (+10 min, then -10 min) with chronyd stopped"
n $A 'systemctl stop chronyd 2>/dev/null; date -s "+10 min" >/dev/null && date'; sleep 120; j1="+10m: $(scrape $A | cut -d' ' -f1-5) alerts=[$(alerts)] probe=[$(probe)]"
n $A 'date -s "-20 min" >/dev/null && date'; sleep 120; j2="-10m: $(scrape $A | cut -d' ' -f1-5) alerts=[$(alerts)] probe=[$(probe)]"
n $A 'date -s "+10 min" >/dev/null; systemctl start chronyd 2>/dev/null; date'; sleep 240; r=$(recover5)
res N1f "$([[ $r != FAIL* ]] && echo PASS || echo CHECK)" "$j1 | $j2 | back: recovered in $r probe=[$(probe)] prom: $("${PR[@]}" logs --since 10m ega-prom 2>&1 | grep -ciE 'out of order|out of bounds') out-of-order lines"
log "=== stress: final"
for h in $A $I $W; do log "final $h: $(scrape $h)"; done
log "final $(mem) | $(gor) alerts: $(alerts)"
cleanup_stress
log "=== stress: done"; cat "$OUT/results.txt"
