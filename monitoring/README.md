# FRR and EVPN monitoring

`rules/frr-alerts.yaml` contains six Prometheus alerts; `rules/frr-alerts_test.yaml`
tests them. Import `dashboards/frr-evpn.json` and `dashboards/appliance.json` into Grafana
(rendered with 11.6.0) and select a Prometheus data source, jobs and instances.

`appliance.json` shows scrape status, overlay path probe RTT, the operstate and carrier of
the `vxlanN`, `br-vniN`, `trunk-br`, `trunk.N` and `wg0` devices, and the traffic of the non-bridge ones from node-exporter, scraped
in its own job with the target identity rules below. The image's node-exporter listens on
127.0.0.1:9100; scraping it from another host needs the access path from CORENET-7704.
A separate job is outside the node-exporter mixin's `nodeExporterSelector` (`job="node"`
upstream, `job="node-exporter"` in kube-prometheus); add it there when rendering the mixin
for its host alerts and dashboards. OpenShift's cluster monitoring ships that selector fixed.

Any Prometheus scraping frr-k8s `frr-metrics` can supply the data. The FRR rules and
dashboard require the per-family BGP, EVPN and per-collector `frrk8s_scrape_success`
(`bgp`, `bfd`, `evpn`) metrics from frr-k8s #528. Older exporters
do not supply the full contract. Configure scraping separately; preserve the
scrape-added `job` and `instance` labels as target identity, unique within the
query domain. There is no required job name. Load the rules through Prometheus's
`rule_files` configuration.

| Alert | Reads | Silent when |
| --- | --- | --- |
| EGAFrrCollectorFailed | Collector success = 0 for 10m | Success = 1 or status absent |
| EGAFrrMetricsGatherErrors | Registry gather/encode errors increasing over 10m for 10m on an FRR target | Flat counter, counter absent, or collector status absent |
| EGABgpSessionDown | BGP session = 0 for 5m | Up, absent, or target's BGP collector = 0 |
| EGABgpEvpnNoPrefixesAccepted | EVPN-family accepted count = 0 with session up for 15m | Nonzero, absent, session not up, or target's BGP collector = 0 |
| EGAEvpnVniNoRemoteVteps | L2 remote-VTEP count = 0 for 15m | Nonzero, absent, or target's EVPN collector = 0 |
| EGABfdSessionDown | BFD session = 0 for 2m | Up, absent, or target's BFD collector = 0 |

Object alerts suppress only on explicit collector failure; absent collector status
does not establish collection health. BGP administrative shutdown also reads 0;
zero prefixes or VTEPs can be intentional. BFD peer/VRF identities can collide.
Prefix and MAC/ARP-ND counts are gauges of occupancy; known VTEPs do not prove
reachability. UPDATE rates measure messages, not individual route changes.
The VNI table shows L2 and L3 counts in separate columns, keeping missing counts blank.

Absent or vanished objects and collectors go undetected: that needs an expected
inventory, which this package does not have. Target down is left
to the platform's TargetDown/`up` alerting. DF/ES has no source in this
package. These FRR signals do not establish forwarding health.

`rules/path-probe-alerts.yaml` (tested by `rules/path-probe-alerts_test.yaml`; add it to
`rule_files` too) alerts on the overlay path probe, which
`evpn_monitoring_path_probe_target` enables; the appliance dashboard's RTT panel shows
fresh samples. A probe fails unless 3 echo replies arrive within 5s (up to 5 requests).
It samples one overlay path and does not identify the failed component.

| Alert | Reads | Silent when |
| --- | --- | --- |
| EGAEvpnPathProbeFailed | Probe success = 0, a textfile read error on a host that reported the probe in the last day, or a probe file older than 60s, for 5m | Success = 1 with a fresh file and no textfile read error, or no probe file in the last day (probe unset, or node-exporter without `--collector.textfile.directory`) |

Run `make check-monitoring` from the repository root.
Host runs (`USE_IMAGE=0`) need promtool (tested with 3.5.0) on PATH and PyYAML.

## AWS transport

Import `dashboards/aws-transport.json` and select a CloudWatch data source, region and
resource IDs in its variables.
Set each `datasourceUid: cloudwatch` in `grafana/aws-transport-alerts.yaml` to that
data source's UID, or provision the data source with `uid: cloudwatch`, and change
`region: default` if needed. The alerts cover every connection, virtual interface and VPN
in that region; replace a `['*']` with a list of IDs to limit them. Copy the file to
Grafana's `provisioning/alerting` directory and restart Grafana. The data source needs read
access to CloudWatch metrics.

| Alert | Reads | Silent when |
| --- | --- | --- |
| EGADxConnectionDown | Connection state below 1 for 10m | Up |
| EGADxVirtualInterfaceBgpDown | Virtual interface BGP status below 1 for 10m | Up |
| EGAVpnTunnelDown | VPN tunnel state below 1 (a tunnel down) for 10m | All tunnels up |

The alerts read 5-minute periods every 5 minutes and wait `for: 10m`, so one fires about
15-20 minutes after the failure. A VPN that uses one of its two tunnels keeps EGAVpnTunnelDown firing; change its
`statistic: Minimum` to `Maximum` and `$B < 1` to `$B == 0` to alert only when every tunnel
is down. The alerts link to the dashboard's panels, so keep its UID when importing. With no CloudWatch data an
alert keeps its last state, so a region without these resources stays quiet. Grafana 11.6 also
treats a failed read, such as expired credentials, as no data, so the failure is not reported;
watch the data source separately. Grafana sends these alerts
through its own notification policies; to route them with the Prometheus alerts, add the
Alertmanager as a data source with Receive Grafana Alerts on, and enable it under
Alerting > Settings.
