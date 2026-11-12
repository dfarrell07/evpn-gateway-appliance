# FRR and EVPN monitoring

`rules/frr-alerts.yaml` contains five Prometheus alerts; `rules/frr-alerts_test.yaml`
tests them. Import `dashboards/frr-evpn.json` into Grafana (rendered with 11.6.0) and
select a Prometheus data source, jobs and instances.

Any Prometheus scraping frr-k8s `frr-metrics` can supply the data. This package
requires the candidate's per-family BGP and EVPN metrics plus the follow-up
`frrk8s_scrape_success{collector="bgp"|"bfd"|"evpn"}` gauges. Older exporters
do not supply the full contract. Configure scraping separately; preserve the
scrape-added `job` and `instance` labels as target identity, unique within the
query domain. There is no required job name. Load the rules through Prometheus's
`rule_files` configuration.

| Alert | Reads | Silent when |
| --- | --- | --- |
| EGAFrrCollectorFailed | Collector success = 0 for 10m | Success = 1 or status absent |
| EGABgpSessionDown | BGP session = 0 for 5m | Up, absent, or target's BGP collector = 0 |
| EGABgpEvpnNoPrefixesReceived | EVPN-family received count = 0 with session up for 15m | Nonzero, absent, session not up, or target's BGP collector = 0 |
| EGAEvpnVniNoRemoteVteps | L2 remote-VTEP count = 0 for 15m | Nonzero, absent, or target's EVPN collector = 0 |
| EGABfdSessionDown | BFD session = 0 for 2m | Up, absent, or target's BFD collector = 0 |

Object alerts suppress only on explicit collector failure; absent collector status
does not establish collection health. BGP administrative shutdown also reads 0;
zero prefixes or VTEPs can be intentional. BFD peer/VRF identities can collide.
Prefix and MAC/ARP-ND counts are gauges of occupancy; known VTEPs do not prove
reachability. UPDATE rates measure messages, not individual route changes.
The VNI table keeps missing counts blank, including counts unsupported by L3 VNIs.

Absent or vanished objects and collectors need slice 7 expected inventory in the
[metrics plan](../plans/context/evpn-aws/frr-metrics-plan.md). Target down is left
to the platform's TargetDown/`up` alerting. DF/ES, transport and latency have no
source in this package. These signals do not establish forwarding health.

Check from the repository root with promtool (tested with 3.5.0) and jq:

```sh
promtool check rules --lint=all --lint-fatal monitoring/rules/frr-alerts.yaml
(cd monitoring/rules && promtool test rules frr-alerts_test.yaml)
jq empty monitoring/dashboards/frr-evpn.json
make check-yaml check-markdown USE_IMAGE=0 OFFLINE=1
```
