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
log "=== A0 baseline: $(mem) | $(gor)"

# ---------- S1 scale: 20k kernel routes redistributed into the appliance's BGP, then 200 extra L2 VNIs
for N in 20000 100000; do
log "=== S1a $N routes in the appliance BGP table"
n $A "python3 -c 'import sys
for i in range($N): print(\"route add blackhole 10.%d.%d.%d/32\" % (250 - i // 62500, i // 250 % 250, i % 250 + 1))' > /tmp/r.batch && ip -batch /tmp/r.batch && vtysh -c 'conf t' -c 'router bgp 65044' -c 'address-family ipv4 unicast' -c 'redistribute kernel' >/dev/null; sleep 45; echo dump_bytes=\$(vtysh -c 'show bgp vrf all json' | wc -c)" | sed 's/^/[S1a] /'
samples=""; for i in 1 2 3 4 5; do samples+="$(scrape $A | cut -d' ' -f1-5) | "; sleep 10; done
pk=$(n $A 'echo "peak=$(( $(systemctl show frr-metrics -p MemoryPeak --value) / 1048576 ))MiB"')
log "S1a $N: $samples $(mem) $pk | $(gor) | prom scrape_duration: $(promq 'scrape_duration_seconds{job="frr-metrics"}')"
res S1a-$N INFO "$N routes: $samples $(mem) $pk prom-scrape-duration $(promq 'scrape_duration_seconds{job="frr-metrics"}')"
n $A 'vtysh -c "conf t" -c "router bgp 65044" -c "address-family ipv4 unicast" -c "no redistribute kernel" >/dev/null; sed -i "s/route add/route del/" /tmp/r.batch; ip -batch /tmp/r.batch; sleep 20'
done
log "=== S1b 200 extra L2 VNIs"
vif=$(n $A "vtysh -c 'show evpn vni json' | python3 -c 'import json,sys; d=json.load(sys.stdin); print(sorted(v[\"vxlanIf\"] for v in d.values() if v[\"type\"]==\"L2\")[0])'")
loc=$(n $A "ip -d -o link show $vif | grep -oE 'local [0-9.]+' | cut -d' ' -f2")
log "VTEP local $loc (from $vif)"
n $A "for i in \$(seq 1 200); do ip link add br-s\$i type bridge && ip link add vx-s\$i type vxlan id \$((30000+i)) local $loc dstport 4789 nolearning && ip link set vx-s\$i master br-s\$i && ip link set vx-s\$i up && ip link set br-s\$i up; done"
sleep 30
samples=""; for i in 1 2 3 4 5; do samples+="$(scrape $A | sed -E 's/sess=\[[^]]*\] //' | cut -d' ' -f1-7) | "; sleep 10; done
log "S1b scrapes: $samples $(mem) | $(gor) | evpn series: $(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -c '^frrk8s_evpn_'")"
res S1b INFO "200 extra VNIs: $samples $(mem)"
n $A 'for i in $(seq 1 200); do ip link del vx-s$i; ip link del br-s$i; done'; sleep 20
left=$(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -cE '^frrk8s_evpn_.*vni=\"30[0-9]{3}\"'")
res S1c "$([[ $left == 0 ]] && echo PASS || echo FAIL)" "after deleting the 200 VNIs: $left of their series left; $(scrape $A | cut -d' ' -f1-5)"

# ---------- S3 abrupt client disconnects, healthy FRR
log "=== S3 50 clients/s with 50ms timeouts for 120s"
before=$(mem); g0=$(gor)
n $A 'end=$((SECONDS+120)); while [ $SECONDS -lt $end ]; do for i in $(seq 50); do curl -sk -o /dev/null --max-time 0.05 https://127.0.0.1:7573/metrics & done; wait; sleep 0.2; done'
sleep 15; after=$(mem); g1=$(gor)
res S3 "$([[ $after == *vtysh=0* && $after == *zombies=0* ]] && echo PASS || echo FAIL)" "before [$before | $g0] after [$after | $g1]; handler errors: $(promq 'promhttp_metric_handler_errors_total{job="frr-metrics"}'); alerts: $(alerts)"

# ---------- S5 malformed vtysh output (wrapper bind-mounted over /usr/bin/vtysh)
log "=== S5 malformed vtysh"
n $A 'cp /usr/bin/vtysh /tmp/vtysh.real && cat > /tmp/vtysh.wrap <<"W"
#!/bin/sh
m=$(cat /tmp/vtysh.mode 2>/dev/null); pat=$(cat /tmp/vtysh.pat 2>/dev/null)
case "$*" in *"$pat"*) case "$m" in
  garbage) echo "{\"broken"; exit 0;;
  empty) exit 0;;
  null) echo null; exit 0;;
  exit1) echo "% simulated failure" >&2; exit 1;;
  huge) head -c 50000000 /dev/zero | tr "\0" "x"; exit 0;;
  slow) sleep 5;;
  stall) sleep 60;;
esac;; esac
exec /tmp/vtysh.real "$@"
W
chmod 755 /tmp/vtysh.wrap && mount --bind /tmp/vtysh.wrap /usr/bin/vtysh && echo wrapped'
for case in "garbage:show evpn vni" "empty:show evpn vni" "null:show evpn vni" "exit1:show evpn vni" "huge:show evpn vni" "slow:show evpn vni" "stall:show evpn vni" "garbage:show bgp vrf all" "huge:show bgp vrf all"; do
	m=${case%%:*} p=${case#*:}
	n $A "echo $m > /tmp/vtysh.mode; echo '$p' > /tmp/vtysh.pat"; sleep 12
	s1=$(scrape $A | cut -d' ' -f1-5); s2=$(scrape $A | cut -d' ' -f1-5); mm=$(mem)
	log "S5 $m [$p]: [$s1] [$s2] $mm"
	res "S5-$m-${p// /_}" INFO "[$s1] [$s2] $mm"
done
n $A 'rm -f /tmp/vtysh.mode; umount /usr/bin/vtysh && echo unwrapped'; sleep 15
res S5-end "$([[ $(scrape $A) == *bgp=1* ]] && echo PASS || echo FAIL)" "after unwrap: $(scrape $A | cut -d' ' -f1-5) $(mem) alerts: $(alerts)"

# ---------- S4 exporter hung (SIGSTOP frr-metrics) 6 min
log "=== S4 SIGSTOP frr-metrics 360s"
n $A 'kill -STOP $(pidof frr-metrics)'; fired=0
for i in $(seq 1 12); do sleep 30; al=$(alerts); [[ $al == *EGAFrrMetricsDown/firing* ]] && fired=1; done
n $A 'kill -CONT $(pidof frr-metrics)'; sleep 90; al=$(alerts)
res S4 "$([[ $fired == 1 && $al != *EGAFrrMetricsDown* ]] && echo PASS || echo FAIL)" "EGAFrrMetricsDown fired=$fired; 90s after CONT alerts: [$al]; $(mem)"

# ---------- L2 CPU starvation 10 min
log "=== L2 CPU burn on the appliance ($(n $A nproc) cpus) for 600s"
n $A 'for i in $(seq $(nproc)); do timeout 600 sh -c "while :; do :; done" >/dev/null 2>&1 & done; echo started'
maxd=0; upz=0; falsealert=""
for i in $(seq 1 20); do sleep 30
	d=$(promq 'scrape_duration_seconds{job="frr-metrics"}' | grep -oE '=[0-9.e+-]+$' | tr -d =); u=$(promq 'up{job="frr-metrics"}' | grep -oE '=[0-9]+$' | tr -d =); al=$(alerts)
	maxd=$(python3 -c "print(max($maxd, float('${d:-0}')))"); [[ $u == 0 ]] && upz=$((upz+1))
	[[ $al == *EGAFrrMetricsDown* || $al == *EGAFrrCollectorFailed* ]] && falsealert+="t=$((i*30))s:$al "
	log "L2 t=$((i*30))s scrape_duration=$d up=$u load=$(n $A 'cut -d" " -f1 /proc/loadavg') alerts=[$al]"
done
sleep 30
res L2 "$([[ $upz == 0 && -z $falsealert ]] && echo PASS || echo FAIL)" "max scrape_duration ${maxd}s, up=0 samples: $upz, false FRR alerts: ${falsealert:-none}; $(mem)"

# ---------- L4 #48 probe under local faults (each 7 min, expect EGAEvpnPathProbeUnavailable, never success)
TF=/var/lib/node_exporter/textfile
probe() { n $A "grep -h '^ega_path_probe_success' $TF/ega-path-probe.prom 2>/dev/null; echo mtime_age=\$(( \$(date +%s) - \$(stat -c %Y $TF/ega-path-probe.prom 2>/dev/null || echo 0) ))s svc=\$(systemctl show ega-path-probe.service -p ActiveState,Result --value | tr '\n' /) timer=\$(systemctl show ega-path-probe.timer -p ActiveState --value)" | tr '\n' ' '; }
pfault() { # name setup teardown
	log "=== L4-$1 for 420s: $(probe)"
	n $A "$2"; local un=0 fake=0 al p
	for i in $(seq 1 14); do sleep 30; al=$(alerts); p=$(probe); [[ $al == *EGAEvpnPathProbeUnavailable/firing* ]] && un=1
		log "L4-$1 t=$((i*30))s $p alerts=[$al]"; done
	n $A "$3"; sleep 120; al=$(alerts); p=$(probe)
	res L4-$1 "$([[ $un == 1 && $al != *EGAEvpnPathProbe* && $p == *"} 1"* ]] && echo PASS || echo FAIL)" "Unavailable fired=$un; 120s after clearing: probe [$p] alerts [$al]"
}
pg=$(n $A 'command -v ping')
pfault readonly "mount --bind $TF $TF && mount -o remount,ro,bind $TF" "umount $TF"
pfault ping-missing "printf '#!/bin/sh\nexit 127\n' > /tmp/noping && chmod 755 /tmp/noping && mount --bind /tmp/noping $pg" "umount $pg"
pfault ping-hang "printf '#!/bin/sh\nexec sleep 3600\n' > /tmp/hangping && chmod 755 /tmp/hangping && mount --bind /tmp/hangping $pg" "umount $pg; systemctl reset-failed ega-path-probe.service"
log "=== stress: final"
for h in $A $I $W; do log "final $h: $(scrape $h)"; done
log "final $(mem) | $(gor) alerts: $(alerts)"
cleanup_stress
log "=== stress: done"; cat "$OUT/results.txt"
