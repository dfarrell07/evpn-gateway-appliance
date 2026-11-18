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

# ---------- L4 (moved from run A): reinstall the probe the e2e path_probe playbook removed, then fault it
mem() { n $A 'p=$(pidof frr-metrics); echo "mem=$(( $(systemctl show frr-metrics -p MemoryCurrent --value) / 1048576 ))MiB nr=$(systemctl show frr-metrics -p NRestarts --value) st=$(systemctl show frr-metrics -p ActiveState --value) fds=$(ls /proc/$p/fd | wc -l) thr=$(awk "/Threads/{print \$2}" /proc/$p/status) vtysh=$(pgrep -c vtysh) zombies=$(ps -eo stat=,comm= | grep -c "^Z.*vtysh")"'; }
ee mon.yml -e target=onprem_appliances > "$OUT/mon-probe-install.log" 2>&1; log "probe reinstall rc=$?"
sleep 90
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
SOAK=${SOAK_SECONDS:-7200}
CSV="$OUT/soak.csv"; FAULTS="$OUT/faults.txt"
echo "t,mem_mib,fds,threads,goroutines,open_fds,rss_mib,vtysh,http,up,alerts" > "$CSV"
sample() {
	local t0=$SECONDS
	while [ ! -f "$OUT/stop" ]; do
		local r; r=$(n $A 'p=$(pidof frr-metrics); m=$(curl -sk -o /tmp/s -w "%{http_code}" --max-time 15 https://127.0.0.1:7573/metrics); echo "$(( $(systemctl show frr-metrics -p MemoryCurrent --value) / 1048576 )),$(ls /proc/$p/fd 2>/dev/null | wc -l),$(awk "/Threads/{print \$2}" /proc/$p/status 2>/dev/null),$(awk "/^go_goroutines /{print \$2}" /tmp/s),$(awk "/^process_open_fds /{print \$2}" /tmp/s),$(awk "/^process_resident_memory_bytes /{printf \"%d\", \$2/1048576}" /tmp/s),$(pgrep -c vtysh),$m"')
		local u; u=$(promq 'up{job="frr-metrics"}' | grep -oE '=[0-9]+$' | tr -d =)
		echo "$((SECONDS - t0)),$r,${u:-?},\"$(alerts)\"" >> "$CSV"
		sleep 60
	done
}
INFRA_PEER=10.44.44.1
bfdn=$(n $A "vtysh -c 'show bfd peers json' | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))'")
vni_con=$(n $A "nmcli -g GENERAL.CONNECTION dev show \$(vtysh -c 'show evpn vni json' | python3 -c 'import json,sys; d=json.load(sys.stdin); print(sorted(v[\"vxlanIf\"] for v in d.values() if v[\"type\"]==\"L2\")[-1])')")
log "=== L1 chaos soak ${SOAK}s; bfd peers on appliance: $bfdn; VNI connection for churn: $vni_con"
sample & SPID=$!
faults=(peer-flap restart-frr restart-frr-metrics stop-bgpd vni-churn); [[ ${bfdn:-0} -gt 0 ]] && faults+=(bfd-flap)
t0=$SECONDS; nf=0
while (( SECONDS - t0 < SOAK - 900 )); do
	sleep $(( 180 + RANDOM % 241 ))
	f=${faults[RANDOM % ${#faults[@]}]}; nf=$((nf+1)); ts=$((SECONDS - t0))
	case $f in
		peer-flap) d=$((60 + RANDOM % 61)); n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'neighbor $INFRA_PEER shutdown'"; sleep $d; al=$(alerts); n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'no neighbor $INFRA_PEER shutdown'"; note="down ${d}s, alerts at end: $al";;
		bfd-flap) p=$(n $A "vtysh -c 'show bfd peers json' | python3 -c 'import json,sys; print(json.load(sys.stdin)[0][\"peer\"])'"); n $A "vtysh -c 'conf t' -c 'bfd' -c 'peer $p' -c 'shutdown'"; sleep 60; al=$(alerts); n $A "vtysh -c 'conf t' -c 'bfd' -c 'peer $p' -c 'no shutdown'"; note="peer $p 60s, alerts at end: $al";;
		restart-frr) n $A 'systemctl restart frr'; sleep 20; note="frr-metrics $(unit $A frr-metrics.service), $(scrape $A | cut -d' ' -f1-5)";;
		restart-frr-metrics) n $A 'systemctl restart frr-metrics'; sleep 15; note="$(scrape $A | cut -d' ' -f1-5)";;
		stop-bgpd) d=$((60 + RANDOM % 151)); n $A 'kill -STOP $(pidof bgpd)'; sleep $d; v=$(n $A 'pgrep -c vtysh'); al=$(alerts); n $A 'kill -CONT $(pidof bgpd)'; note="stopped ${d}s, vtysh at end=$v, alerts at end: $al";;
		vni-churn) n $A "nmcli con down '$vni_con'" >/dev/null; sleep 60; c=$(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -c '^frrk8s_evpn_'"); n $A "nmcli con up '$vni_con'" >/dev/null; note="evpn series while down: $c";;
	esac
	echo "$ts $f :: $note" | tee -a "$FAULTS"
	rec=$(wait_all_ok $A 300); echo "   recovered after $rec; alerts now: $(alerts)" | tee -a "$FAULTS"
done
last=$((SECONDS - t0)); log "last fault at ${last}s; quiet until end"
while (( SECONDS - t0 < SOAK )); do sleep 60; done
touch "$OUT/stop"; wait $SPID 2>/dev/null
al=$(alerts)
python3 - "$CSV" > "$OUT/soak-summary.txt" <<'PY'
import csv, sys, statistics as st
rows = list(csv.DictReader(open(sys.argv[1])))
def col(k, a, b): 
    v = [float(r[k]) for r in rows[a:b] if r.get(k) not in (None, "", "?")]
    return round(st.mean(v), 1) if v else None
n = len(rows); w0, w1 = 15, 30
for k in ("mem_mib", "fds", "threads", "goroutines", "open_fds", "rss_mib"):
    print(k, "warm(min15-30)", col(k, w0, w1), "last15", col(k, max(n - 15, 0), n), "max", max((float(r[k]) for r in rows if r[k] not in ("", "?")), default=None))
print("vtysh max", max(int(r["vtysh"] or 0) for r in rows))
print("http codes", sorted(set(r["http"] for r in rows)))
print("samples", n)
PY
cat "$OUT/soak-summary.txt"
growth=$(python3 - "$OUT/soak-summary.txt" <<'PY'
import sys
bad = []
for line in open(sys.argv[1]):
    p = line.split()
    if len(p) >= 6 and p[1] == "warm(min15-30)" and p[2] != "None" and p[4] != "None":
        w, l = float(p[2]), float(p[4])
        if w > 0 and l > w * 1.2 and l - w > 2: bad.append(f"{p[0]} {w}->{l}")
print(";".join(bad))
PY
)
codes=$(grep '^http codes' "$OUT/soak-summary.txt"); vmax=$(awk '/^vtysh max/{print $3}' "$OUT/soak-summary.txt")
res L1 "$([[ -z $growth && ${vmax:-99} -le 6 && $codes != *5* && $al == none ]] && echo PASS || echo FAIL)" "faults=$nf (last at ${last}s); growth flags: ${growth:-none}; vtysh max $vmax; $codes; alerts 15m after last fault: $al; see soak.csv, faults.txt"
log "=== stress: final"
for h in $A $I $W; do log "final $h: $(scrape $h)"; done
cleanup_stress
log "=== stress: done"; cat "$OUT/results.txt"
