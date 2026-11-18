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
samples() { local o=""; for i in 1 2 3 4 5; do o+="$(scrape $A | sed -E 's/sess=\[[^]]*\] //' | cut -d' ' -f1-7) | "; sleep 10; done; echo "$o"; }
log "=== N2a 1000 extra L2 VNIs"
vif=$(n $A "vtysh -c 'show evpn vni json' | python3 -c 'import json,sys; d=json.load(sys.stdin); print(sorted(v[\"vxlanIf\"] for v in d.values() if v[\"type\"]==\"L2\")[0])'")
loc=$(n $A "ip -d -o link show $vif | grep -oE 'local [0-9.]+' | cut -d' ' -f2")
t0=$SECONDS; n $A "for i in \$(seq 1 1000); do ip link add br-s\$i type bridge && ip link add vx-s\$i type vxlan id \$((30000+i)) local $loc dstport 4789 nolearning && ip link set vx-s\$i master br-s\$i && ip link set vx-s\$i up && ip link set br-s\$i up; done"
log "created in $((SECONDS - t0))s"; sleep 60
s1=$(samples); ns=$(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -c '^frrk8s_evpn_'"); sd=$(promq 'scrape_duration_seconds{job="frr-metrics"}'); sc=$(promq 'scrape_samples_scraped{job="frr-metrics"}')
res N2a INFO "1000 extra VNIs: evpn series=$ns; $s1 prom: $sd $sc; $(mem) | $(gor)"
t0=$SECONDS; n $A 'for i in $(seq 1 1000); do ip link del vx-s$i; ip link del br-s$i; done'; td=$((SECONDS - t0))
t1=$SECONDS; while (( SECONDS - t1 < 300 )); do left=$(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -cE '^frrk8s_evpn_.*vni=\"3[0-9]{4}\"'"); [[ $left == 0 ]] && break; sleep 5; done
res N2b "$([[ $left == 0 ]] && echo PASS || echo FAIL)" "delete took ${td}s; series cleared $((SECONDS - t1))s after the delete finished (left=$left); $(mem)"
log "=== N2c 2 VRFs with 2 iBGP peers each (unreachable), then flap the infra peer"
n $A 'for v in 1 2; do ip link add vrf-s$v type vrf table $((900+v)) && ip link set vrf-s$v up; done; vtysh -c "conf t" -c "router bgp 65044 vrf vrf-s1" -c "neighbor 192.0.2.11 remote-as 65044" -c "neighbor 192.0.2.12 remote-as 65044" -c "exit" -c "router bgp 65044 vrf vrf-s2" -c "neighbor 192.0.2.21 remote-as 65044" -c "neighbor 192.0.2.22 remote-as 65044" >/dev/null; sleep 30; vtysh -c "show bgp vrf all summary json" | python3 -c "import json,sys; d=json.load(sys.stdin); print({k: len((v.get(\"ipv4Unicast\") or {}).get(\"peers\", {})) for k, v in d.items()})"' | sed 's/^/[N2c] /'
s2=$(samples); sp=$(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -E '^frrk8s_bgp_session_up' | tr '\n' ' '")
for i in 1 2 3; do n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'neighbor 10.44.44.1 shutdown'"; sleep 90; n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'no neighbor 10.44.44.1 shutdown'"; sleep 60; done
al=$(alerts); vt=$(n $A 'vtysh -c "show bgp vrf all json" | wc -c')
res N2c INFO "VRF fan-out: $s2 session series: $sp | after 3 infra flaps alerts: $al | bgp vrf all json bytes=$vt | $(mem)"
n $A 'vtysh -c "conf t" -c "no router bgp 65044 vrf vrf-s1" -c "no router bgp 65044 vrf vrf-s2" >/dev/null; for v in 1 2; do ip link del vrf-s$v; done'; sleep 60
left=$(n $A "curl -sk https://127.0.0.1:7573/metrics | grep -cE 'vrf=\"vrf-s[12]\"'"); res N2d "$([[ $left == 0 ]] && echo PASS || echo FAIL)" "VRFs removed: $left series left; $(scrape $A | cut -d' ' -f1-5); alerts after 60s: $(alerts)"
log "=== N3a 20 restart cycles of the service set (containers cannot reboot)"
for i in $(seq 1 20); do n $A 'systemctl restart frr frr-metrics node-exporter'; sleep 20; done
r=$(n $A 'ss -Hltnp | grep -cE ":(7573|9100) "'); orph=$(n $A 'systemctl list-units --all --no-legend | grep -ciE "frr-exporter|frr_exporter|ega-path-probe.*(failed|not-found)"')
res N3a "$([[ $r == 2 && $orph == 0 ]] && echo PASS || echo FAIL)" "after 20 cycles: listeners on 7573/9100=$r, orphan/failed units=$orph, $(mem), $(scrape $A | cut -d' ' -f1-5)"
log "=== N3b 10x evpn_monitoring re-apply toggling frr_exporter, then idempotency"
fails=0; for i in $(seq 1 10); do v=$([ $((i % 2)) = 1 ] && echo false || echo true); ee mon.yml -e "{\"monitoring\": {\"node_exporter\": true, \"frr_exporter\": $v}}" > "$OUT/toggle-$i.log" 2>&1 || fails=$((fails+1)); done
ee mon.yml > "$OUT/idem-1.log" 2>&1; ee mon.yml > "$OUT/idem-2.log" 2>&1; rc=$?
rec=$(grep -A4 'PLAY RECAP' "$OUT/idem-2.log" | grep -oE '^\S+ +: .*changed=[0-9]+' | sed -E 's/ +: ok=[0-9]+ +/ /' | tr '\n' ' ')
ports=$(for h in $A $I $W; do n $h 'ss -Hltn | grep -c ":7573 "'; done | tr '\n' ' ')
units=$(for h in $A $I $W; do n $h 'systemctl is-active frr-metrics; systemctl list-units --all --no-legend | grep -c frr.exporter'; done | tr '\n' ' ')
res N3b "$([[ $fails == 0 && $rc == 0 && $rec != *changed=[1-9]* ]] && echo PASS || echo FAIL)" "toggle failures=$fails; second converge: $rec; 7573 listeners per host: $ports; frr-metrics state + legacy units per host: $units"
log "=== N3c teardown.yml then deploy.yml (redeploy path)"
ee network.evpn_gateway.teardown > "$OUT/teardown.log" 2>&1; t=$?; after_td=$(for h in $A $I $W; do n $h 'systemctl is-active frr-metrics; systemctl is-enabled frr-metrics'; done | tr '\n' ' ')
ee network.evpn_gateway.deploy > "$OUT/redeploy.log" 2>&1; d=$?; sleep 60
after_dp=$(for h in $A $I $W; do n $h 'systemctl is-active frr-metrics'; done | tr '\n' ' ')
res N3c "$([[ $t == 0 && $d == 0 && $after_td != *" active"* && $after_dp == "active active active " ]] && echo PASS || echo FAIL)" "teardown rc=$t frr-metrics after teardown: $after_td | deploy rc=$d after: $after_dp | $(scrape $A | cut -d' ' -f1-5)"
log "=== N5b hostile neighbor JSON on the real per-VRF command (show bgp vrf <VRF> neighbors json)"
n $A "vtysh -c 'show bgp vrf default neighbors json'" > "$OUT/neigh-real.json"
python3 - "$OUT/neigh-real.json" "$OUT" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); k = next(iter(d)); v = d[k]; out = sys.argv[2]
def w(n, b): open(f"{out}/nb-{n}", "wb").write(b if isinstance(b, bytes) else b.encode())
w("nest", "[" * 10000 + "]" * 10000)
w("bigpeer", json.dumps({"p" * 1048576: v}))
w("quotes", json.dumps({'10.9.9.9"} 1\nfrrk8s_fake{a="b\\': v, "a\nb": v}))
w("nonutf8", json.dumps({"PEER": v}).encode().replace(b"PEER", b"pe\xff\xfeer"))
q = json.loads(json.dumps(v)); q["addressFamilyInfo"] = {"l2VpnEvpn": {"acceptedPrefixCounter": 18446744073709551616, "sentPrefixCounter": 1}}; w("huge", json.dumps({k: q}))
w("dupkeys", "{" + json.dumps(k) + ":" + json.dumps(v) + "," + json.dumps(k) + ":" + json.dumps(v) + "}")
PY
n $A 'cp /usr/bin/vtysh /tmp/vtysh.real 2>/dev/null; mkdir -p /tmp/nasty; cat > /tmp/vtysh.nb <<"W"
#!/bin/sh
m=$(cat /tmp/vtysh.mode 2>/dev/null)
case "$*" in *"neighbors json"*) [ -n "$m" ] && { cat "/tmp/nasty/$m"; exit 0; };; esac
exec /tmp/vtysh.real "$@"
W
chmod 755 /tmp/vtysh.nb && mount --bind /tmp/vtysh.nb /usr/bin/vtysh && echo wrapped'
for m in nest bigpeer quotes nonutf8 huge dupkeys; do
	n $A "cat > /tmp/nasty/nb-$m" < "$OUT/nb-$m"; n $A "echo nb-$m > /tmp/vtysh.mode"; sleep 12
	code=$(n $A 'curl -sk --max-time 20 -o /tmp/n.out -w "%{http_code}" https://127.0.0.1:7573/metrics'); n $A 'cat /tmp/n.out' > "$OUT/n5b-$m.out"
	pc=$("${PR[@]}" exec -i ega-prom promtool check metrics < "$OUT/n5b-$m.out" 2>&1 | grep -viE '_total" suffix|no help text|lint' | head -3 | tr '\n' ' ')
	ss=$(grep -E '^frrk8s_scrape_success' "$OUT/n5b-$m.out" | sed -E 's/frrk8s_scrape_success\{collector="([a-z]+)"\} /\1=/' | tr '\n' ' ')
	sess=$(grep -c '^frrk8s_bgp_session_up' "$OUT/n5b-$m.out"); fk=$(grep -c '^frrk8s_fake' "$OUT/n5b-$m.out")
	res "N5b-$m" "$([[ $code == 200 && -z $pc && $fk == 0 ]] && echo PASS || echo FAIL)" "http=$code success: $ss session_up series=$sess injected=$fk promtool: ${pc:-clean}; $(mem)"
done
n $A 'rm -f /tmp/vtysh.mode; umount /usr/bin/vtysh && echo unwrapped'; sleep 15
res N5b-end "$([[ $(scrape $A) == *bgp=1* ]] && echo PASS || echo FAIL)" "after unwrap: $(scrape $A | cut -d' ' -f1-5)"
recover5() { # name: everything back within 5 min of clearing
	local t0=$SECONDS out al
	while (( SECONDS - t0 < 300 )); do out=$(scrape $A); al=$(alerts); [[ $out == http=200* && $out == *bgp=1* && $out == *bfd=1* && $out == *evpn=1* && $out == *sess=*:1* && $al == none ]] && { echo "$((SECONDS - t0))s"; return 0; }; sleep 10; done
	echo "FAIL(scrape: $out alerts: $al)"; return 1
}
log "=== N1g session down + VRF discovery (show bgp vrfs json) alternating hang (30s) and fast failure, 10 min"
n $A 'cat > /tmp/vtysh.alt <<"W"
#!/bin/sh
case "$*" in *"show bgp vrfs json"*)
  c=$(cat /tmp/alt.n 2>/dev/null || echo 0); echo $((c+1)) > /tmp/alt.n
  [ $((c % 2)) = 0 ] && exec sleep 30 || { echo "% simulated" >&2; exit 1; };;
esac
exec /tmp/vtysh.real "$@"
W
chmod 755 /tmp/vtysh.alt; [ -f /tmp/vtysh.real ] || cp /usr/bin/vtysh /tmp/vtysh.real; mount --bind /tmp/vtysh.alt /usr/bin/vtysh && echo alt-wrapped'
n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'neighbor 10.44.44.1 shutdown'"
gap=""; nz=""; h5=""; t0=$SECONDS
while (( SECONDS - t0 < 600 )); do sleep 30; al=$(alerts); c=$(promq 'count(ALERTS{alertstate="firing",severity="critical"})' | grep -oE '=[0-9]+$' | tr -d =)
	s=$(scrape $A); [[ $s == http=5* ]] && h5+="t=$((SECONDS - t0))s:${s%% *} "; [[ $s == *bgp=1* || $s == *bfd=1* ]] && nz+="t=$((SECONDS - t0))s "
	(( SECONDS - t0 > 240 )) && [[ -z $c || $c == 0 ]] && gap+="t=$((SECONDS - t0))s "
	log "N1g t=$((SECONDS - t0))s critical_firing=${c:-0} scrape=[$s] alerts=[$al] up=$(promq 'up{job="frr-metrics"}' | grep -oE '=[0-9]+$')"; done
n $A 'umount /usr/bin/vtysh; rm -f /tmp/alt.n; echo unwrapped'; n $I "vtysh -c 'conf t' -c 'router bgp 65100' -c 'no neighbor 10.44.44.1 shutdown'"
r=$(recover5)
res N1g "$([[ -z $gap && -z $nz && -z $h5 ]] && echo PASS || echo FAIL)" "no critical alert after 4m at: ${gap:-never}; bgp/bfd success=1 at: ${nz:-never}; 5xx at: ${h5:-never}; recovered in $r"
log "=== stress: final"
for h in $A $I $W; do log "final $h: $(scrape $h)"; done
log "final $(mem) | $(gor) alerts: $(alerts)"
cleanup_stress
log "=== stress: done"; cat "$OUT/results.txt"
