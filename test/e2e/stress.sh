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

# ---------- Run D: 6h overlapping-fault soak (N4), HA Prometheus pair, extra scrape load
SOAK=${SOAK_SECONDS:-21600}
CSV="$OUT/soak.csv"; FAULTS="$OUT/faults.txt"
echo "t,mem_mib,fds,threads,goroutines,open_fds,rss_mib,vtysh,http,nrestarts,up1,up2,alerts" > "$CSV"
"${PR[@]}" rm -f ega-prom2 >/dev/null 2>&1
"${PR[@]}" run -d --name ega-prom2 --net container:clab-ega-evpn-appliance -v "${lab_dir}/prom:/etc/prom:ro,z" \
	quay.io/prometheus/prometheus:v3.5.0 --config.file=/etc/prom/prometheus.yml \
	--web.listen-address=127.0.0.1:19091 --storage.tsdb.path=/prometheus >/dev/null || log "prom2 start FAILED"
up2() { n $A "curl -s --max-time 10 -G 127.0.0.1:19091/api/v1/query --data-urlencode 'query=up{job=\"frr-metrics\"}'" | python3 -c 'import json,sys
try: print(json.load(sys.stdin)["data"]["result"][0]["value"][1])
except Exception: print("?")'; }
sample() {
	local t0=$SECONDS
	while [ ! -f "$OUT/stop" ]; do
		local r; r=$(n $A 'p=$(pidof frr-metrics); m=$(curl -sk -o /tmp/s -w "%{http_code}" --max-time 15 https://127.0.0.1:7573/metrics); echo "$(( $(systemctl show frr-metrics -p MemoryCurrent --value) / 1048576 )),$(ls /proc/$p/fd 2>/dev/null | wc -l),$(awk "/Threads/{print \$2}" /proc/$p/status 2>/dev/null),$(awk "/^go_goroutines /{print \$2}" /tmp/s),$(awk "/^process_open_fds /{print \$2}" /tmp/s),$(awk "/^process_resident_memory_bytes /{printf \"%d\", \$2/1048576}" /tmp/s),$(pgrep -c vtysh),$m,$(systemctl show frr-metrics -p NRestarts --value)"')
		local u; u=$(promq 'up{job="frr-metrics"}' | grep -oE '=[0-9]+$' | tr -d =)
		echo "$((SECONDS - t0)),$r,${u:-?},$(up2),\"$(alerts)\"" >> "$CSV"
		sleep 60
	done
}
INFRA_PEER=10.44.44.1
WG=$(n $A 'wg show interfaces 2>/dev/null | cut -d" " -f1')
vni_con=$(n $A "nmcli -g GENERAL.CONNECTION dev show \$(vtysh -c 'show evpn vni json' | python3 -c 'import json,sys; d=json.load(sys.stdin); print(sorted(v[\"vxlanIf\"] for v in d.values() if v[\"type\"]==\"L2\")[-1])')")
n $A "nohup sh -c 'end=\$((\$(date +%s)+$SOAK)); while [ \$(date +%s) -lt \$end ]; do curl -sk -o /dev/null --max-time 10 https://127.0.0.1:7573/metrics; sleep 0.5; done' >/dev/null 2>&1 &"
log "=== L1D overlapping-fault soak ${SOAK}s; HA pair + 2 rps client; wg=$WG vni=$vni_con"
fault() { # name -> runs one fault to completion, prints a note
	local d
	case $1 in
		peer-flap) d=$((60 + RANDOM % 121)); n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'neighbor $INFRA_PEER shutdown'"; sleep $d; n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'no neighbor $INFRA_PEER shutdown'"; echo "peer-flap ${d}s";;
		restart-frr) n $A 'systemctl restart frr'; echo "restart-frr";;
		restart-infra-frr) n $I 'systemctl restart frr'; echo "restart-infra-frr";;
		restart-frr-metrics) n $A 'systemctl restart frr-metrics'; echo "restart-frr-metrics";;
		kill9-frr-metrics) n $A 'kill -9 $(pidof frr-metrics)'; echo "kill9-frr-metrics";;
		kill9-bgpd) n $A 'kill -9 $(pidof bgpd)'; echo "kill9-bgpd";;
		stop-bgpd) d=$((60 + RANDOM % 241)); n $A 'kill -STOP $(pidof bgpd)'; sleep $d; n $A 'kill -CONT $(pidof bgpd)'; echo "stop-bgpd ${d}s";;
		stop-zebra) d=$((30 + RANDOM % 151)); n $A 'kill -STOP $(pidof zebra)'; sleep $d; n $A 'kill -CONT $(pidof zebra)'; echo "stop-zebra ${d}s";;
		vni-churn) n $A "nmcli con down '$vni_con'" >/dev/null; sleep 60; n $A "nmcli con up '$vni_con'" >/dev/null; echo "vni-churn 60s";;
		wg-down) d=$((60 + RANDOM % 181)); [ -n "$WG" ] && { n $A "ip link set $WG down"; sleep $d; n $A "systemctl restart wg-quick@$WG"; }; echo "wg-down ${d}s ($WG)";;
	esac
}
all=(peer-flap restart-frr restart-infra-frr restart-frr-metrics kill9-frr-metrics kill9-bgpd stop-bgpd stop-zebra vni-churn wg-down)
sample & SPID=$!
t0=$SECONDS; nf=0; nk=0
while (( SECONDS - t0 < SOAK - 900 )); do
	sleep $(( 120 + RANDOM % 121 ))
	k=$(( 1 + RANDOM % 3 )); picks=$(printf '%s\n' "${all[@]}" | shuf -n $k | tr '\n' ' '); ts=$((SECONDS - t0)); nf=$((nf+1))
	[[ $picks == *kill9-frr-metrics* ]] && nk=$((nk+1))
	pids=(); for f in $picks; do fault $f > "$OUT/f.$f" 2>&1 & pids+=($!); sleep $(( RANDOM % 20 )); done
	al=$(alerts); wait "${pids[@]}"; notes=$(cat "$OUT"/f.* 2>/dev/null | tr '\n' ';'); rm -f "$OUT"/f.*
	echo "$ts [$picks] :: $notes alerts mid: $al" | tee -a "$FAULTS"
	rec=$(wait_all_ok $A 420); echo "   recovered after $rec; alerts now: $(alerts); vtysh=$(n $A 'pgrep -c vtysh') unit=$(unit $A frr-metrics.service)" | tee -a "$FAULTS"
done
last=$((SECONDS - t0)); log "last fault at ${last}s; quiet until end"
while (( SECONDS - t0 < SOAK )); do sleep 60; done
touch "$OUT/stop"; wait $SPID 2>/dev/null
al=$(alerts); nr=$(n $A 'systemctl show frr-metrics -p NRestarts --value'); st=$(unit $A frr-metrics.service)
python3 - "$CSV" > "$OUT/soak-summary.txt" <<'PY'
import csv, sys, statistics as st
rows = list(csv.DictReader(open(sys.argv[1])))
def col(k, a, b):
    v = [float(r[k]) for r in rows[a:b] if r.get(k) not in (None, "", "?")]
    return round(st.mean(v), 1) if v else None
n = len(rows)
for k in ("mem_mib", "fds", "threads", "goroutines", "open_fds", "rss_mib"):
    print(k, "warm(min15-30)", col(k, 15, 30), "last15", col(k, max(n - 15, 0), n), "max", max((float(r[k]) for r in rows if r[k] not in ("", "?")), default=None))
def slope(k):
    pts = [(float(r["t"]) / 3600, float(r[k])) for r in rows[15:] if r.get(k) not in (None, "", "?")]
    if len(pts) < 10: return None
    mx = sum(x for x, _ in pts) / len(pts); my = sum(y for _, y in pts) / len(pts)
    den = sum((x - mx) ** 2 for x, _ in pts)
    return round(sum((x - mx) * (y - my) for x, y in pts) / den, 3) if den else None
for k in ("mem_mib", "fds", "threads", "goroutines", "open_fds", "rss_mib"):
    print("slope/h", k, slope(k))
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
res L1D "$([[ -z $growth && ${vmax:-99} -le 12 && $codes != *5* && $al == none && $st == *active* ]] && echo PASS || echo FAIL)" "fault rounds=$nf (kill9-frr-metrics in $nk), NRestarts=$nr, unit $st; growth flags: ${growth:-none}; vtysh max $vmax; $codes; alerts 15m after last fault: $al"
"${PR[@]}" rm -f ega-prom2 >/dev/null 2>&1
log "=== stress: final"
for h in $A $I $W; do log "final $h: $(scrape $h)"; done
cleanup_stress
log "=== stress: done"; cat "$OUT/results.txt"
