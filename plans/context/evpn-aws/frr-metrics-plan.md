# FRR metrics and observability plan (CORENET-7504)

[CORENET-7504](https://redhat.atlassian.net/browse/CORENET-7504) covers appliance dashboards
and alerts. Refreshed 2026-11-12; [details](frr-metrics-details.md) hold source evidence and
implementation contracts. “Ask N” refers to the numbered asks below.

## Requirements

| 7504 criterion | Delivered by |
| --- | --- |
| 1. Replace the legacy FRR exporter with the frr-k8s metrics binary | Chunk A |
| 2. Expose required EVPN metrics in the frr-k8s metrics binary | frr-k8s #528; chunk E (ES/DF) |
| 3. Appliance, VLAN and tunnel status views | Chunk B |
| 4. BGP sessions, prefix counts and route churn | EGA #44 (churn meaning: ask 1) |
| 5. VNI and MAC learning behavior | EGA #44 (learning meaning: ask 1) |
| 6. DX, VPN, BFD, latency and bandwidth health | EGA #44 (BFD); chunks B (bandwidth), C (DX, VPN) and D (latency) |
| 7. Alerts for BGP, VTEP, BFD, transport and DF failures | EGA #44 (BGP, BFD; VTEP as lost membership: ask 1); chunks C (transport) and E (DF) |

## Status and next steps

| Work | State |
| --- | --- |
| frr-k8s [#519](https://github.com/metallb/frr-k8s/pull/519): standalone serving | Merged 2026-11-10 (`088e638`) |
| frr-k8s [#528](https://github.com/metallb/frr-k8s/pull/528): per-family prefixes, VNI inventory, L2 counts, per-collector `frrk8s_scrape_success` | Open, head `33715fe`; reaches `frr-rhel9` in the next `openshift/frr` sync after it merges |
| EGA [#44](https://github.com/openshift/evpn-gateway-appliance/pull/44): alerts and dashboard | Open; see [rules and dashboards](#rules-and-dashboards-buildable-now) |

Next: [chunks A–E](#implementation-slices).

## Exporter options

[Decision 16](kickoff-decisions.md#decisions-at-a-glance): frr-k8s `frr-metrics`, as Jira requires.

## Where metrics are scraped and shown

No scrape stack is selected (ask 2). The chunks produce Prometheus rules and Grafana dashboards
that any selected stack can load; [evidence](frr-metrics-details.md#scrape-path-evidence).

## Rules and dashboards buildable now

EGA #44 adds `monitoring/`: six alerts with promtool tests, one Grafana dashboard over
`frrk8s_*` series and `make check-monitoring`.

## Implementation slices

Closing 7504 needs chunks A–E (S: days; M: one to three weeks).

### A. Run frr-metrics instead of the legacy exporter (M)

- Criteria 1–2.
- Build: rewrite and enable `image/rhel10/frr-metrics.service` to run
  `podman exec frr /frr-metrics --disable-metrics-auth --metrics-bind-address=127.0.0.1`
  inside the running router container, with `BindsTo=` and `After=frr-container.service`,
  `Restart=always`, and an `ExecStop=` that kills that process, since Podman does not forward stop
  signals to exec sessions ([units](frr-metrics-details.md#proposed-units-ownership-and-e2e-checks)).
  In `evpn_monitoring`, drive this unit from the `frr_exporter` switch, remove
  `tynany/frr_exporter`, mask the unit when disabled and tear down on every group
  ([integration](frr-metrics-details.md#concrete-ega-integration-work)).
- Depends: an `frr-rhel9` image with #519 and #528 (ask 3); EGA #29 and #41 edit the same units.
- Test: `image/tools/smoke-nested.py` requires the unit and every `frrk8s_scrape_success` at 1.
  A new `test/ansible/playbooks/monitoring.yml` in e2e checks expected peers up, EVPN prefix
  counts and VTEP VNI inventory, then that stopping the unit with the router still running frees
  `:9141`, and re-enable and teardown.

### B. Appliance, VLAN and tunnel views (S)

- Criteria 3 and 6 (bandwidth).
- Build: `monitoring/dashboards/appliance.json` over node-exporter, already in the image: host up,
  and per VXLAN, bridge, VLAN and WireGuard device its operstate, carrier and traffic. Its job and
  instance variables come from `node_uname_info`; `monitoring/check_dashboards.py` also scopes
  `node_*` selectors.
- Depends: EGA #44.
- Test: `make check-monitoring`.

### C. Direct Connect and VPN health (S)

- Criteria 6 and 7 (transport).
- Build: `monitoring/dashboards/aws-transport.json` on Grafana's CloudWatch data source: DX
  `ConnectionState` and `VirtualInterfaceBgpStatus`, VPN `TunnelState` and `TunnelDataIn`/`Out`
  per tunnel, with resource IDs as variables. `monitoring/grafana/aws-transport-alerts.yaml`
  provisions Grafana alerts on a DX connection, virtual interface or VPN tunnel down, since DX can
  end on a customer router and VPN backup can keep EVPN BGP up. `monitoring/check_dashboards.py`
  skips CloudWatch files.
- Depends: EGA #44; a Grafana with CloudWatch read access (ask 2); for the live test, the
  7500 two-tunnel AWS VPN.
- Test: `make check-monitoring`; in AWS, import both files and stop one tunnel: only its alert fires.

### D. Path latency (S)

- Criterion 6 (latency).
- Build: on each VTEP appliance, an `evpn_monitoring` timer pings one gateway that
  `evpn_health_check` already pings, with a deadline, and writes RTT and success to a textfile
  under `/var/lib/node_exporter/textfile`. In `image/rhel10/node-exporter.service`, mount that
  directory read-only with `:z` so SELinux allows reads, and set `--collector.textfile.directory`. Add an
  RTT panel to B that hides samples older than two probe intervals, using `node_textfile_mtime_seconds`.
- Depends: B.
- Test: probe unit tests; e2e adds delay and sees RTT rise, then stops the timer and sees the panel empty.

### E. Ethernet segment and DF (M)

- Criteria 2 and 7 (DF).
- Build: in frr-k8s, add an ES collector reading `show evpn es detail json` with the archived
  prototype's parser (`frrk8s_evpn_es_oper_up` and `frrk8s_evpn_es_df` by `esi`) and its own
  `frrk8s_scrape_success{collector="es"}`, so an ES failure cannot silence VNI alerts. In EGA, alert
  when an ESI seen in `frrk8s_evpn_es_oper_up` has not had exactly one DF for longer than the agreed
  allowance, counting a missing role as zero, gated on the `es` collector.
- Depends: #528; frr-k8s agreement to collect ES/DF (ask 4); 7502 multihoming (EGA #43) and
  its DF allowance (ask 5). Ships as its own frr-k8s PR and reaches the image in a later
  `openshift/frr` sync.
- Test: Go tests on the prototype's captured ES states; promtool, including a quiet DF handover and
  both members down or election-pending.

## Asks and upstream order

1. **PM (decision 1):** accept #44's UPDATE-rate and MAC-occupancy views as route churn and MAC
   learning, and its lost remote-VTEP membership and BGP alerts as VTEP failure.
2. **OpenShift Monitoring:** the supported stack for scraping appliances and loading these rules
   and dashboards, including Grafana with CloudWatch access.
3. **Decision 10 owner:** approve the `frr-rhel9` payload that chunk A runs.
4. **frr-k8s maintainers:** merge #528; agree to ES/DF collection.
5. **7502 owner:** the DF handover allowance.
