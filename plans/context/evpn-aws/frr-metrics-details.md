# FRR metrics details (CORENET-7504)

Build contracts for [chunks A–E](frr-metrics-plan.md#implementation-slices).

## Source baseline and repository boundaries

EGA contains the image units, Ansible collection and e2e entry points; exporter changes
belong in frr-k8s and reach the appliance through `openshift/frr`.
The [plan](frr-metrics-plan.md#status-and-next-steps) tracks #519, #528 and EGA #44.
Merged source alone does not establish appliance runtime qualification.

The inspected [EGA baseline, `cbc7d43`](https://github.com/openshift/evpn-gateway-appliance/blob/cbc7d436e9836c51ee7f8b51c49bd9b533d93024/image/rhel10/Containerfile),
embeds FRR and node-exporter; its metrics unit is unused and the collection runs the legacy
exporter.

## Existing series

Series names, labels and semantics are defined by #528's [metrics README](https://github.com/metallb/frr-k8s/blob/33715fe8d8ae9462cba9ba3a440930375cc686d8/cmd/metrics/README.md)
and EGA #44's `monitoring/README.md`.

Chunk E ports the ES parser from the [archived prototype](https://github.com/dfarrell07/frr-k8s/tree/87f63e17f5d234c03f1b9ddd721f0960b50d1f37/cmd/metrics).
It always reports `frrk8s_evpn_es_oper_up` for a local segment, but `frrk8s_evpn_es_df` only for
ready, operational, non-bypassed segments with no election pending; count a missing role as zero.

## Failure visibility and deadlines

frr-k8s #528 reports `frrk8s_scrape_success` per collector (`bgp`, `bfd`, `evpn`); chunk E adds `es`.
Chunk A's tests require every collector at 1; a collector at 0 omits its failed measurements
and keeps successful ones.

## Legacy migration contract

The comparison baseline is [tynany/frr_exporter v1.12.0, `85392e48`](https://github.com/tynany/frr_exporter/tree/85392e48b7b85c243298f23faf0a92821a7f7a28/collector).

| Legacy signal | Migration meaning |
| --- | --- |
| BGP state, prefixes and message totals by AFI/SAFI | Preserve peer/VRF and EVPN-specific prefix visibility; legacy administrative-down state 2 becomes 0 |
| `frr_bgp_l2vpn_evpn_{mac,arp_nd,remote_vtep}_count_total` | Gauges with `vni,type,vxlanIf,tenantVrf`; replace with #528's L2 occupancy and VNI inventory |
| BFD state, uptime and peer count | Only meaningful for configured sessions; retain awareness of the peer/VRF identity limitation |

The candidate omits legacy BGP/BFD uptime gauges. Preserve meanings, not misleading `_total`
gauge suffixes or the L3 remote-VTEP `-1` sentinel. Occupancy derivatives and UPDATE rates
are not learning-event counts. Keep per-MAC/IP diagnostics out of labels.

## What the prototype's checks become

The reviewed `evpn-on-cloud@1c8e88873af8` health role runs during deployment and through
`health-check.yml`; it is not continuous monitoring.

| Implemented check | Signal for A–E |
| --- | --- |
| Expected BGP adjacencies Established | `frrk8s_bgp_session_up`; session state alone does not prove EVPN exchange |
| Relay EVPN `pfxRcd > 0` | Per-peer/VRF EVPN accepted-prefix gauge; aggregate IPv4+EVPN counts cannot preserve this check |
| Workload/on-prem VNI lists a remote VTEP | Known remote-VTEP count per L2 VNI; it cannot verify an individual member or reachability |
| Per-stretch gateway pings | Deploy/e2e forwarding checks; chunk D supplies continuous gateway RTT |

FRR uses the same per-family count for summary `pfxRcd` and neighbor
`acceptedPrefixCounter`. Receipt and advertised counts do not prove end-to-end propagation.

## Runtime shape if `frr-metrics` is chosen

`frr:embedded` ships `/frr-metrics`, and the router container already mounts the FRR
sockets and vtysh configuration it needs. Run it in that container with `podman exec`, so
it adds no mounts, labels or users; host networking lets it bind host loopback. Its privileges
follow the router container's, which CORENET-7704 owns.

## Interim exporter from the embedded 4.22 image

The embedded 4.22 `/frr-metrics` lacks #528's series, so chunk A needs the updated image.

## Concrete EGA integration work

The unused metrics unit expects the wrong binary/unit path. `evpn_monitoring` recognizes
`frr-exporter.service`, otherwise starts legacy Podman; a rename alone can create two exporters.

- Drive `frr-metrics.service` from the `frr_exporter` switch and remove the legacy
  `frr-exporter.service` and `frr_exporter` container resources. Stop owning services before
  container removal so restart policies cannot recreate them.
- Disable persistently across router restart/reboot and clear overrides on re-enable.
  Cover teardown and redeploy on every production group; the baseline teardown removes
  exporters only on-prem.
- Test configuration-triggered router restarts. The handler's fallback uses `frr_image`,
  which cannot establish same-image pairing.

## Proposed units, ownership and e2e checks

- Install the image-owned `frr-metrics.service` with
  `frr-container.service.wants/frr-metrics.service`, `BindsTo=`, `After=` and `Restart=always`:
  a router restart kills the exec'd exporter, and systemd restarts it once the router is back.
  Podman does not forward stop signals to exec sessions, so `ExecStop=` kills the exporter
  inside the container.
- Mask the vendor `/usr/lib` metrics unit when disabled. A regular legacy unit in `/etc`
  can block masking and needs deliberate migration.
- On RHEL 10 with SELinux enforcing, test router stop/restart/crash, configuration-triggered
  restart, reboot, unit stop with the router running, disable, re-enable, teardown and redeploy. `/livez` is not scrape completeness.

## Scraping, expectations, dashboards and rules

Keep target down, collection failed, object missing and object down distinct. Zero
comparisons miss absent series; required missing counts remain unknown. Scope joins to the
intended source and match VNIs by appliance/VRF/VNI so duplicate names cannot hide failure.

For chunk B, VXLAN/WireGuard operstate `unknown` can carry traffic, so `node_network_up=0`
alone is not a failure. Interface bytes are not a BUM counter.

The image node-exporter has no textfile collector configured; chunk D adds a `:z` read-only
mount, the flag and a freshness check, since `/rootfs` keeps the host's `var_lib_t` label. AWS state/traffic metrics do not supply on-prem latency.

## Scrape-path evidence

No scrape stack is selected. Cluster frr-k8s ServiceMonitors do not discover appliances;
API availability alone does not establish a supported appliance scrape path.
The selected stack must load the plan's Prometheus rules and Grafana dashboards,
including a CloudWatch data source for chunk C.
