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

# ---------- T1 peer flap: stop FRR on infra-router (the appliance's peer) for 150s
log "=== T1 peer flap (infra-router frr stopped 150s)"
n $I systemctl stop frr
log "infra frr-metrics after stopping frr: $(unit $I frr-metrics.service)"
seen0=0 fired=0
for i in $(seq 1 10); do
	sleep 15; s=$(scrape $A); al=$(alerts); log "t=$((i*15))s A: $s | alerts: $al"
	[[ $s == *:0\ * ]] && seen0=1; [[ $al == *EGABgpSessionDown/firing* ]] && fired=1
done
n $I systemctl start frr
sleep 5
infra_fm=$(unit $I frr-metrics.service)
log "infra frr-metrics after starting frr again: $infra_fm"
[[ $infra_fm == active* ]] || { log "frr-metrics stayed down on infra; starting it by hand to continue"; n $I systemctl start frr-metrics; }
rec=$(wait_all_ok $A 240)
sleep 30; al=$(alerts); after=$(scrape $A); n_after=$(sed -E 's/.*nseries=([0-9]+).*/\1/' <<<"$after")
log "recovered in $rec; alerts now: $al; A: $after"
ok=PASS; [[ $seen0 == 1 && $fired == 1 && $rec != FAIL* && $al != *EGABgpSessionDown* && $n_after == "$BASE_N" ]] || ok=FAIL
res T1 $ok "session0=$seen0 alertFired=$fired recovered=$rec alertsAfter=[$al] series $BASE_N->$n_after"
res T1-unit "$([[ $infra_fm == active* ]] && echo PASS || echo FAIL)" "frr-metrics after 'systemctl stop frr; systemctl start frr' on infra: $infra_fm"

# ---------- T1b silent peer loss: blackhole the appliance from infra-router (hold timer path)
log "=== T1b silent peer loss (blackhole on infra-router)"
peer=$(python3 -c '
import json
d = json.load(open("'"$OUT"'/a-bgp-summary.json"))
ps = set()
for vrf in ([d] if "ipv4Unicast" in d or "l2VpnEvpn" in d else d.values()):
    for af in vrf.values():
        if isinstance(af, dict): ps.update(af.get("peers", {}).keys())
print(" ".join(sorted(ps)))')
log "appliance peers: $peer"
aaddrs=$(n $A "ip -4 -o addr | awk '{print \$4}' | cut -d/ -f1 | tr '\n' ' '")
iaddrs=$(n $I "ip -4 -o addr | awk '{print \$4}' | cut -d/ -f1 | tr '\n' ' '")
ipeer=""; for p in $peer; do [[ " $iaddrs " == *" $p "* ]] && ipeer=$p; done
log "infra-router address peered by appliance: ${ipeer:-none}; appliance addrs: $aaddrs"
if [[ -n $ipeer ]]; then
	n $A "ip route add blackhole $ipeer/32" && log "blackholed $ipeer on appliance"
	t0=$SECONDS seen0=0
	while (( SECONDS - t0 < 240 )); do sleep 10; s=$(scrape $A); [[ $s == *"$ipeer:0"* ]] && { seen0=$((SECONDS - t0)); break; }; done
	log "A: $s | alerts: $(alerts)"
	n $A "ip route del blackhole $ipeer/32"
	rec=$(wait_all_ok $A 240)
	res T1b "$([[ $seen0 != 0 && $rec != FAIL* ]] && echo PASS || echo FAIL)" "session_up 0 after ${seen0}s of silence (hold timer); recovered=$rec"
else
	res T1b SKIP "could not map the appliance's BGP peer to an infra-router address"
fi

# ---------- T2 appliance service restarts
log "=== T2 frr / frr-metrics restarts on the appliance"
n $A systemctl restart frr
codes=""; t0=$SECONDS
for i in $(seq 1 15); do codes+="$(scrape $A | cut -d' ' -f1-5); "; sleep 2; done
log "during/after restart frr: $codes"
fm=$(unit $A frr-metrics.service); rec=$(wait_all_ok $A 180)
res T2a "$([[ $fm == active* && $rec != FAIL* ]] && echo PASS || echo FAIL)" "systemctl restart frr: frr-metrics=$fm, all collectors 1 after $rec"
n $A systemctl stop frr
sleep 3; during=$(scrape $A); fm_stopped=$(unit $A frr-metrics.service)
log "frr stopped: scrape=[$during] frr-metrics=[$fm_stopped]"
sleep 20; log "frr stopped 20s, prom up{frr-metrics}: $(promq 'up{job="frr-metrics"}') alerts: $(alerts)"
n $A systemctl start frr; sleep 15
fm_after=$(unit $A frr-metrics.service)
log "after 'systemctl start frr': frr-metrics=[$fm_after]"
[[ $fm_after == active* ]] || n $A systemctl start frr-metrics
rec=$(wait_all_ok $A 180)
res T2b "$([[ $fm_after == active* ]] && echo PASS || echo FAIL)" "stop frr -> scrape [$during], frr-metrics [$fm_stopped]; start frr -> frr-metrics [$fm_after]; recovered $rec"
n $A systemctl restart frr-metrics; t0=$SECONDS; rec=$(wait_all_ok $A 60)
res T2c "$([[ $rec != FAIL* ]] && echo PASS || echo FAIL)" "systemctl restart frr-metrics: all collectors 1 after $rec"
n $A 'kill -9 $(pidof frr-metrics)'; sleep 2; log "after kill -9: $(unit $A frr-metrics.service)"
rec=$(wait_all_ok $A 60)
res T2d "$([[ $rec != FAIL* ]] && echo PASS || echo FAIL)" "kill -9 frr-metrics: back with all collectors 1 after $rec; unit $(unit $A frr-metrics.service)"
n $A 'kill -9 $(pidof bgpd)'; codes=""
for i in $(seq 1 8); do codes+="$(scrape $A | cut -d' ' -f1-5); "; sleep 2; done
log "bgpd killed: $codes"
rec=$(wait_all_ok $A 180)
res T2e "$([[ $codes != *http=5* && $rec != FAIL* ]] && echo PASS || echo FAIL)" "kill -9 bgpd (watchfrr restarts it): no 5xx=[$([[ $codes != *http=5* ]] && echo yes || echo no)], recovered $rec; samples: $codes"

# ---------- T3 vtysh hang: SIGSTOP bgpd, then zebra
for d in bgpd zebra; do
	log "=== T3 $d SIGSTOP 30s"
	n $A "kill -STOP \$(pidof $d)"; samples=""; maxt=0
	for i in 1 2 3; do s=$(scrape $A); samples+="[$s] "; tt=$(sed -E 's/.* t=([0-9.]+)s.*/\1/' <<<"$s"); maxt=$(python3 -c "print(max($maxt,$tt))"); sleep 5; done
	log "$d stopped: $samples"
	nv=$(n $A 'pgrep -c vtysh'); n $A "kill -CONT \$(pidof $d)"
	sleep 12; nv2=$(n $A 'pgrep -c vtysh')
	rec=$(wait_all_ok $A 240)
	ok=PASS; python3 -c "import sys; sys.exit(0 if $maxt < 10 else 1)" || ok=FAIL; [[ $samples == *http=200* ]] || ok=FAIL; [[ $rec == FAIL* ]] && ok=FAIL; [[ $nv2 != 0 ]] && ok=FAIL
	res T3-$d $ok "max scrape ${maxt}s (<10s); vtysh procs during=$nv after-CONT=$nv2; recovered $rec; samples: $samples"
done

# ---------- T4 VNI churn: take one L2 VNI's VXLAN down, then restore
log "=== T4 VNI churn"
read -r vni vif < <(python3 -c '
import json
d = json.load(open("'"$OUT"'/a-evpn-vni.json"))
l2 = sorted((v["vni"], v.get("vxlanIf")) for v in d.values() if v.get("type") == "L2")
print(*l2[-1])')
con=$(n $A "nmcli -g GENERAL.CONNECTION dev show $vif")
log "VNI $vni on $vif (NM connection '$con')"
n $A "nmcli con down '$con'" >/dev/null; sleep 12
s=$(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -E '^frrk8s_evpn_' | grep -c 'vni=\"$vni\"'")
zv=$(n $A "vtysh -c 'show evpn vni $vni json' | head -c 200")
log "after down: series with vni=$vni: $s; zebra: $zv; scrape: $(scrape $A)"
n $A "nmcli con up '$con'" >/dev/null; sleep 15
s2=$(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -E '^frrk8s_evpn_' | grep -c 'vni=\"$vni\"'")
res T4 "$([[ $s == 0 && $s2 -gt 0 ]] && echo PASS || echo FAIL)" "VNI $vni down: $s series left (want 0); back up: $s2 series; scrape after: $(scrape $A | cut -d' ' -f1-5)"

# ---------- T5 re-converge idempotency and the switch
log "=== T5 idempotency"
ee network.evpn_gateway.deploy > "$OUT/deploy-rerun.log" 2>&1; rc=$?
log "deploy rerun rc=$rc; recap:"; grep -A5 'PLAY RECAP' "$OUT/deploy-rerun.log" | tail -5
chg=$(grep -B1 -E '^changed:' "$OUT/deploy-rerun.log" | grep -E '^TASK' | sort -u)
log "changed tasks on rerun:"; printf '%s\n' "$chg"
monchg=$(grep -c evpn_monitoring <<<"$chg")
res T5a "$([[ $rc == 0 && $monchg == 0 ]] && echo PASS || echo FAIL)" "deploy.yml rerun rc=$rc, changed evpn_monitoring tasks=$monchg, all changed tasks: $(tr '\n' ';' <<<"$chg")"
ee mon.yml > "$OUT/mon-1.log" 2>&1; ee mon.yml > "$OUT/mon-2.log" 2>&1; rc=$?
recap=$(grep -A4 'PLAY RECAP' "$OUT/mon-2.log" | grep -oE '^\S+ +: .*changed=[0-9]+' | sed -E 's/ +: ok=[0-9]+ +/ /' | tr '\n' ' ')
res T5b "$([[ $rc == 0 && $recap != *changed=[1-9]* ]] && echo PASS || echo FAIL)" "evpn_monitoring-only converge twice, second recap: $recap"
ee mon.yml -e '{"monitoring": {"node_exporter": true, "frr_exporter": false}}' > "$OUT/mon-off.log" 2>&1; rc1=$?
off="A=$(unit $A frr-metrics.service) I=$(unit $I frr-metrics.service) W=$(unit $W frr-metrics.service)"
sleep 30; log "switch off: $off; prom up: $(promq 'up{job="frr-metrics"}') alerts: $(alerts)"
ee mon.yml > "$OUT/mon-on.log" 2>&1; rc2=$?
on="A=$(unit $A frr-metrics.service) I=$(unit $I frr-metrics.service) W=$(unit $W frr-metrics.service)"
res T5c "$([[ $rc1 == 0 && $rc2 == 0 && $off != *active\ running* && $on != *inactive* ]] && echo PASS || echo FAIL)" "false: rc=$rc1 $off | unset: rc=$rc2 $on"

# ---------- T10 upgrade from main: a legacy frr_exporter container is removed
log "=== T10 legacy container removal"
n $A 'tar -cf - -T /dev/null | podman import -q - localhost/empty:legacy >/dev/null && podman create -q --name frr_exporter localhost/empty:legacy /x >/dev/null && podman ps -a --format "{{.Names}}"'
ee mon.yml -e target=onprem_appliances > "$OUT/mon-legacy.log" 2>&1; rc=$?
left=$(n $A 'podman ps -a --format "{{.Names}}" | grep -c "^frr_exporter$"'); n $A 'podman rmi -f localhost/empty:legacy >/dev/null 2>&1'
res T10 "$([[ $rc == 0 && $left == 0 ]] && echo PASS || echo FAIL)" "converge rc=$rc, frr_exporter containers left=$left, frr-metrics $(unit $A frr-metrics.service)"

# ---------- T9 concurrent scrapes
log "=== T9 20 concurrent scrapes"
cc=$(n $A 'for i in $(seq 20); do curl -sk -o /tmp/c$i -w "%{http_code} %{time_total}\n" --max-time 30 https://127.0.0.1:7573/metrics & done; wait; grep -h "^frrk8s_scrape_success" /tmp/c* | awk "{print \$2}" | sort | uniq -c | tr "\n" " "; rm -f /tmp/c*')
log "$cc"
codes=$(head -20 <<<"$cc" | awk '{print $1}' | sort | uniq -c | tr '\n' ' '); maxt=$(head -20 <<<"$cc" | awk '{print $2}' | sort -n | tail -1)
res T9 "$([[ $codes == *"20 200"* ]] && echo PASS || echo FAIL)" "codes: $codes max ${maxt}s; success values: $(tail -1 <<<"$cc")"

# ---------- T7 + T6: unreachable probe target for 6 min while scraping frr-metrics every second
log "=== T7 overlay forwarding loss (VXLAN dropped on the appliance) + T6 1s scrape loop"
rss() { n $A 'for p in frr-metrics node_exporter; do pid=$(pidof $p); echo -n "$p rss=$(ps -o rss= -p $pid | tr -d " ")kB fds=$(ls /proc/$pid/fd | wc -l) "; done; echo -n "vtysh=$(pgrep -c vtysh)"'; }
r0=$(rss); log "rss start: $r0"
ee mon.yml -e target=onprem_appliances -e evpn_monitoring_path_probe_target=10.42.1.250 > "$OUT/mon-probe-bad.log" 2>&1; rc=$?
msg=$(grep -m1 -oE 'evpn_monitoring_path_probe_target must[^"]*' "$OUT/mon-probe-bad.log")
pr0=$(n $A 'grep -h "^ega_path_probe_success" /var/lib/node_exporter/textfile/*.prom'); st0=$(unit $A ega-path-probe.timer)
res T7c "$([[ $rc != 0 && -n $msg && $pr0 == *'"10.42.1.2"'* ]] && echo PASS || echo FAIL)" "target 10.42.1.250 (not a cloud_gateway): rc=$rc msg=[$msg]; existing probe kept: $pr0 timer [$st0]"
n $A 'nft -f - <<<"table inet ega_stress { chain out { type filter hook output priority 0; udp dport 4789 drop; }; }"' && log "VXLAN output dropped on appliance"
n $A 'end=$((SECONDS+420)); f=0; while [ $SECONDS -lt $end ]; do curl -sk -o /dev/null --max-time 10 https://127.0.0.1:7573/metrics || f=$((f+1)); sleep 1; done; echo curl_failures=$f' > "$OUT/loop.txt" &
lp=$!
for i in 1 2 3 4 5 6 7; do
	sleep 60
	log "t=$((i*60))s rss: $(rss) | probe: $(n $A 'grep -h "^ega_path_probe" /var/lib/node_exporter/textfile/*.prom | tr "\n" " "') | svc: $(unit $A ega-path-probe.service) | alerts: $(alerts)"
done
wait $lp; r1=$(rss); al=$(alerts)
res T6 INFO "rss start [$r0] end [$r1]; $(cat "$OUT/loop.txt")"
pr=$(n $A 'grep -h "^ega_path_probe_success" /var/lib/node_exporter/textfile/*.prom')
nres=$(unit $A ega-path-probe.service)
res T7a "$([[ $pr == *" 0" && $al == *EGAEvpnPathProbeFailed/firing* ]] && echo PASS || echo FAIL)" "probe: $pr; service: $nres; alerts: $al"
n $A 'nft delete table inet ega_stress'; rc=$?; log "VXLAN drop removed rc=$rc"
sleep 240; pr=$(n $A 'grep -h "^ega_path_probe_success" /var/lib/node_exporter/textfile/*.prom'); al=$(alerts)
res T7b "$([[ $rc == 0 && $pr == *" 1" && $al != *EGAEvpnPathProbeFailed* ]] && echo PASS || echo FAIL)" "VXLAN restored rc=$rc probe: $pr alerts: $al"

log "=== stress: final"
for h in $A $I $W; do log "final $h: $(scrape $h)"; done
log "final alerts: $(alerts)"
"${PR[@]}" logs ega-prom 2>&1 | grep -iE 'error|warn' | tail -5
cleanup_stress
log "=== stress: done"; cat "$OUT/results.txt"
