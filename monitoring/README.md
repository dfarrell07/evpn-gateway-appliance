# EGA monitoring drafts (CORENET-7504)

DRAFT. These are Prometheus alert rules, their `promtool test rules` cases and a panel list
for the BGP, EVPN, BFD and interface layers. They are not wired into the collection or CI. Alert
names, job names, inventory series, thresholds and `for:` values are proposals until the
7504 owner accepts them; see
the section "Rules and dashboards buildable now" of `plans/context/evpn-aws/frr-metrics-plan.md`
in the draft plan, [EGA #24](https://github.com/openshift/evpn-gateway-appliance/pull/24).

## Scrape contract (assumed)

- Jobs `ega-frr-metrics` and `ega-node-exporter`. `ega-frr-metrics` is any exporter that emits
  the series below: frr-k8s's `frr-metrics` for BGP and BFD, and for the per-family BGP,
  `frrk8s_evpn_*` and `frrk8s_scrape_collector_*` series either an upstream change or
  [frr-metrics-exporter](https://github.com/dfarrell07/frr-metrics-exporter) (a standalone prototype), which emits them today. The rules are written to the series names, not the binary.
- Every target carries static labels `appliance`, `role` and `site`, plus `pair` for HA.
  Rules join on `appliance`, never `instance`.
- FRR uses `frr defaults traditional` (keepalive 60 s, hold 180 s), so a silent path loss
  pages about 8 minutes later and no interface alert covers it (`wg0` stays `unknown`).
  BFD or shorter timers, not a shorter `for:`, reduce that.

## Expected inventory

Rendered as a generated `PrometheusRule` with one recording rule per item
(`expr: vector(<value>)`). The `peer` label must match FRR's neighbor key exactly.

| Series | Labels | Value |
| --- | --- | --- |
| `ega_expected_target` | appliance, role, site, pair, job | 1 |
| `ega_expected_bgp_session` | appliance, role, site, pair, vrf, peer, peer_role, redundancy_group, admin_down, expect_prefixes | 1 |
| `ega_expected_bgp_max_prefix` | appliance, vrf, peer | configured `maximum-prefix` |
| `ega_expected_bfd_session` | appliance, role, site, pair, vrf, peer, bgp_peer | 1 |
| `ega_expected_interface` | appliance, role, site, pair, device | 1 |
| `ega_expected_vni` | appliance, role, site, pair, vrf, vni | 1 |
| `ega_expected_interface_mtu_bytes` | appliance, device | expected MTU |
| `ega_expected_inventory_items` | appliance | count of target, BGP, BFD, interface and VNI items |
| `ega_maintenance` (optional) | appliance | above 0 while in maintenance |

- `role` is `onprem`, `relay` or `workload`; `peer_role` is the far end's `role`. `site`,
  `pair` and `peer_role` only route and label alerts.
- `redundancy_group` names sessions that back each other up. A session down is critical
  when no session in its group is up, or when it has no group; otherwise a warning.
  Groups span appliances, so names must be unique across sites (for example
  `<pair>/<peer_role>`).
- `admin_down` and `expect_prefixes` are `"true"` or `"false"`; a missing `admin_down`
  means not down. `expect_prefixes="true"` declares that the peer must relay EVPN routes;
  `EGAEvpnNoPrefixesReceived` then watches the `l2vpn/evpn` family, which IPv4 routes cannot mask.
- `vni` is the VNI number as a string (10000 plus the VLAN), one `ega_expected_vni` item per
  stretched VLAN on an appliance that carries it; the relay has none. `vrf` is the tenant VRF
  zebra reports (`default` for an L2 VNI without a VRF).
- `bgp_peer` is the BGP neighbor registered with the BFD session (`neighbor X bfd`);
  leave it out for a standalone session. Limits and MTUs are separate series because
  PromQL cannot compare a label with a value.
- There is no "appliance unreachable" alert. `EGAExporterDown` only reports a failed
  scrape; a signal distinct from transport failure depends on the scrape path the plan
  has not chosen.
- The collection on `main` supplies no `site`, `pair` or interface MTU yet, so leave those
  out until it does.

## Rule design

- `ega-alerts.yaml` stays a static file apart from the generated inventory, so deleting
  the inventory cannot remove `EGAInventoryMissing`. Both must evaluate in the same
  Prometheus (label both `openshift.io/prometheus-rule-evaluation-scope: leaf-prometheus`
  in user-workload monitoring).
- Set `ega_maintenance` on every host a deploy or teardown run touches, for the whole run:
  `deploy.yml` configures the relay before on-prem, and teardown leaves the exporters
  running, so both would otherwise page.
- Inhibit `EGAFrrBgpSeriesMissing`, `EGAFrrMetricsGatherErrors` and
  `EGANodeCollectorFailed` only on the same appliance's `EGAExporterDown`
  (`equal: [appliance]`). Never inhibit the far side's `EGABgpSessionDown`: it is the
  best transport signal.
- promtool cannot test rule reloads. Check on a live Prometheus that removing an inventory
  item and reloading clears its alert.

## What reads what

| Alert | Reads | Silent when |
| --- | --- | --- |
| `EGAEvpnNoPrefixesReceived` | `frrk8s_bgp_family_received_prefixes{afi="l2vpn",safi="evpn"}` | the session is not up |
| `EGAEvpnVniMissing` | `frrk8s_evpn_vni_info{type="L2"}` | the EVPN read is failing (see `EGAFrrCollectorFailed`) |
| `EGAEvpnVniNoRemoteVtep` | `frrk8s_evpn_remote_vteps` | the VNI is missing (then `EGAEvpnVniMissing` fires) |
| `EGAFrrCollectorFailed` | `frrk8s_scrape_collector_success` | the appliance is in maintenance |

DF failures and the DX, VPN, latency and bandwidth criteria have no data source yet, so they
have no rules: DF needs EVPN multihoming, and the AWS transport and a latency measure need the
7504 owner's choice (the plan's "DX, VPN and latency" row).

## Check

With promtool 3.5.0:

```bash
promtool check rules --lint=all --lint-fatal monitoring/rules/ega-alerts.yaml
cd monitoring/rules && promtool test rules ega-alerts_test.yaml ega-alerts_exporter_test.yaml
```

`ega-alerts_exporter_test.yaml` feeds the real output of frr-metrics-exporter (FRR 10.4.3, two
routers with BGP, BFD and an L2 and an L3 VNI) through the rules with only the scrape labels
added, so a label change in the exporter shows up here.
