# FRR metrics and observability plan (CORENET-7504)

[CORENET-7504](https://redhat.atlassian.net/browse/CORENET-7504) covers appliance dashboards
and alerts. Refreshed 2026-11-17; [details](frr-metrics-details.md) hold source evidence.

## Requirements

| 7504 criterion | Delivered by |
| --- | --- |
| 1. Replace the legacy FRR exporter with the frr-k8s metrics binary | Chunk A |
| 2. Expose required EVPN metrics in the frr-k8s metrics binary | frr-k8s #528; ES/DF series: CORENET-7502 (chunk E) |
| 3. Appliance, VLAN and tunnel status views | Chunk B (interfaces); chunk C (AWS VPN tunnel state). Appliance-side per-tunnel IPsec status is out of 7504 ([decision 16](kickoff-decisions.md#gate-c-stage--trial-publication)) and follows CORENET-7500's appliance IPsec work |
| 4. BGP sessions, prefix counts and route churn | #528 (per-family prefixes) and EGA #44 (sessions, prefixes, churn) |
| 5. VNI and MAC learning behavior | #528 (VNI series) and EGA #44 (learning) |
| 6. DX, VPN, BFD, latency and bandwidth health | EGA #44 (BFD); chunks B (interface bandwidth), C (DX and VPN state and throughput) and D (latency) |
| 7. Alerts for BGP, VTEP, BFD and transport failures | EGA #44 (BGP, BFD, VTEP membership); chunks C (transport) and D (VTEP forwarding); DF: CORENET-7502 (chunk E) |

Under [decision 1](kickoff-decisions.md#start-now-without-waiting-for-engineering) (2026-11-17), route churn (row 4) is each BGP peer's rate of UPDATE messages sent and
received, not prefix adds or withdrawals, and MAC learning (row 5) is each L2 VNI's MAC and ARP/ND
entry counts over time, not learn or age-out rates. #44's FRR dashboard plots both; neither has an alert.

## Status and next steps

| Work | Where |
| --- | --- |
| Standalone serving (`--disable-metrics-auth`) | frr-k8s [#519](https://github.com/metallb/frr-k8s/pull/519), merged 2026-11-10 (`088e638`) |
| Per-family prefixes, VNI inventory, L2 and L3 VNI counts, per-collector `frrk8s_scrape_success` | frr-k8s [#528](https://github.com/metallb/frr-k8s/pull/528) |
| frr-metrics in the image | EGA #51 (draft, CORENET-7506), from the frr-k8s pin in `image/rhel10/frr-metrics/go.mod` |

## Exporter choice

[Decision 16](kickoff-decisions.md#decisions-at-a-glance): frr-k8s `frr-metrics`, as Jira requires.

## Where metrics are scraped and shown

Proposed, not decided: the deployment's own Prometheus and Grafana, with EGA shipping rule files
and dashboards but no monitoring stack. Packaging and publishing them is CORENET-7522's. OpenShift user-workload monitoring, the Cluster
Observability Operator, ACM or a push path remain open until [ask 3](#asks-and-upstream-order) is answered. The image's
node-exporter binds HTTP `127.0.0.1:9100`; with #51, `frr-metrics` binds `127.0.0.1:7573`
(HTTPS, self-signed certificate). Remote scraping needs an access path, which CORENET-7704 owns;
[evidence](frr-metrics-details.md#scrape-path-evidence).

## Rules and dashboards

EGA #44 adds `monitoring/`: FRR alerts with promtool tests, an FRR dashboard over `frrk8s_*`
series, chunks B and C, a runbook for each alert and `make check-monitoring`; #48 adds chunk D
and its runbooks. Alerts on `frrk8s_*` signals shared with BGP Cloud Connector's
[`rules-frrk8s.yaml`](https://github.com/openshift/bgp-cloud-connector/blob/8e0b01bc3b0773970b5717d8b85df047f6002de3/config/prometheus/rules-frrk8s.yaml)
keep its severity and hold time; #44's `monitoring/README.md` covers the differences.

## Implementation chunks

Closing 7504 needs chunks A–D; E moved to CORENET-7502 (S: days; M: one to three weeks).

### A. Run frr-metrics instead of the legacy exporter (S)

- Build: `evpn_monitoring` drives #51's `frr-metrics.service` from the `frr_exporter` switch
  and removes `tynany/frr_exporter`; EGA #53 (draft, stacked on #51) has the details.
- Depends: #51; #528 merged, then #53 moves the pin.

### B. Appliance, VLAN and tunnel views (S)

`monitoring/dashboards/appliance.json` over node-exporter, already in the image; EGA
[#44](https://github.com/openshift/evpn-gateway-appliance/pull/44).

### C. Direct Connect and VPN health (S)

`monitoring/dashboards/aws-transport.json` and Grafana-managed alerts on CloudWatch DX and VPN
state; EGA #44.

### D. Overlay path probe (S)

An opt-in `evpn_monitoring` probe of one overlay path, its two alerts and an RTT panel; EGA
[#48](https://github.com/openshift/evpn-gateway-appliance/pull/48), stacked on #44.

### E. Ethernet segment and DF (M)

Moved to CORENET-7502 ([decision 16](kickoff-decisions.md#gate-c-stage--trial-publication), 2026-11-17), which delivers EVPN multihoming
([networking spec](networking-spec.md) item 6): without Ethernet segments a DF alert has no data.
The hand-off branches [`evpn-es-metrics`](https://github.com/dfarrell07/frr-k8s/tree/fba99aa22caa8d4b8c7d4feb803b110fc09823a1) (frr-k8s) and [`corenet-7504-evpn-df`](https://github.com/dfarrell07/evpn-gateway-appliance/tree/9d88b8f9aee70317f325c630d77965877420fcf6) (EGA) hold the frr-k8s ES collector
(series and omission rules in its `cmd/metrics/README.md`), the DF alert and their tests; 7502
sets the DF handover allowance.

## Asks and upstream order

1. **Decision 10 owner:** approve #51's RPM-based FRR and host `frr-metrics` runtime for chunk A
   ([runtime shape](frr-metrics-details.md#runtime-shape-of-frr-metrics)).
2. **frr-k8s maintainers:** merge #528.
3. **OpenShift Monitoring:** whether appliance metrics should feed user-workload monitoring, the
   Cluster Observability Operator or ACM rather than the deployment's own Prometheus, and what
   scrape configuration and RBAC that needs ([earlier questions](https://github.com/openshift/evpn-gateway-appliance/blob/a7739d046379655fa628808ccb72d971cc0cc4c3/plans/context/evpn-aws/frr-metrics-plan.md#where-metrics-are-scraped-and-shown)).
