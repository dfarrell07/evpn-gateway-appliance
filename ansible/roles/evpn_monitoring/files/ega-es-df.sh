#!/bin/sh
# CORENET-7763 producer: report every local Ethernet segment's designated-
# forwarder role and DF eligibility through node-exporter's textfile collector.
# Eligibility is computed here because zebra reports a down segment as non-DF
# and a bypassed or not-ready one as DF; the DF alert counts only members that
# are oper up, ready for BGP and not in bypass. A failed or empty read replaces
# the file with only probe_success 0, so the member drops out of the alert
# rather than casting a false non-DF vote. EGA_ES_DF_SITE (set by the role: the pair's sorted VTEP
# addresses) becomes a site label so separate pairs, which all share the role's fixed ESI,
# stay apart in the alert.
set -eu

prom_file="${EGA_ES_DF_PROM:-/var/lib/node_exporter/textfile/ega_es_df.prom}"
tmp_file="${prom_file}.tmp"
mkdir -p "$(dirname "$prom_file")"

es_json="$(timeout 10 podman exec frr vtysh -d zebra -c 'show evpn es detail json' 2>/dev/null)" || true

# HELP/TYPE lines precede the series; python emits one df and one eligible
# series per local segment and exits 0 only on a parseable read.
if [ -n "$es_json" ] && printf '%s\n' "$es_json" | python3 -c '
import json, os, sys

site = os.environ.get("EGA_ES_DF_SITE", "")
es_list = json.load(sys.stdin)
if isinstance(es_list, dict):  # single-segment output
    es_list = [es_list]

print("# HELP ega_evpn_es_df This VTEP is the designated forwarder of the Ethernet segment (1) or not (0).")
print("# TYPE ega_evpn_es_df gauge")
print("# HELP ega_evpn_es_eligible DF eligibility: oper up, ready for BGP and not in bypass.")
print("# TYPE ega_evpn_es_eligible gauge")
for es in es_list:
    flags = set(es.get("flags", []))
    if "local" not in flags:
        continue
    esi = es["esi"]
    df = 1 if "df" in flags else 0
    eligible = 1 if {"operUp", "readyForBgp"} <= flags and "bypass" not in flags else 0
    labels = "esi=\"%s\"" % esi
    if site:
        labels += ",site=\"%s\"" % site
    print(f"ega_evpn_es_df{{{labels}}} {df}")
    print(f"ega_evpn_es_eligible{{{labels}}} {eligible}")
' > "$tmp_file"; then
  probe_success=1
else
  probe_success=0
  {
    echo "# HELP ega_evpn_es_probe_success The last DF-state read and parse succeeded (1) or not (0)."
    echo "# TYPE ega_evpn_es_probe_success gauge"
    printf 'ega_evpn_es_probe_success %s\n' "$probe_success"
  } > "$tmp_file"
  chmod 0644 "$tmp_file"
  mv "$tmp_file" "$prom_file"
  exit 0
fi

printf '# HELP ega_evpn_es_probe_success The last DF-state read and parse succeeded (1) or not (0).\n# TYPE ega_evpn_es_probe_success gauge\nega_evpn_es_probe_success %s\n' "$probe_success" >> "$tmp_file"
chmod 0644 "$tmp_file"
mv "$tmp_file" "$prom_file"
