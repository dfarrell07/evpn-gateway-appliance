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

BGP state, aggregate prefix gauges and message counters use `peer,vrf`. State 1 means
Established; administrative shutdown reads 0. `frrk8s_bgp_updates_total` and
`frrk8s_bgp_updates_total_received` are counters of messages, not route additions/withdrawals.
Announced/received-prefix `_total` series are gauges: never `rate()` them. Existing totals
sum all families; message counters remain session-wide. Preserve existing names and labels.

[#528](https://github.com/metallb/frr-k8s/pull/528) adds:

| Series | Labels | Contract |
| --- | --- | --- |
| `frrk8s_bgp_family_announced_prefixes`, `frrk8s_bgp_family_received_prefixes` | `peer,vrf,afi,safi` | Gauges for `ipv4/unicast`, `ipv6/unicast`, `l2vpn/evpn`; explicit zero is exported, missing counts stay absent |
| `frrk8s_evpn_vni_info` | `vni,vrf,type,interface` | Observed L2/L3 VNI inventory, value 1 |
| `frrk8s_evpn_macs`, `frrk8s_evpn_neighbors`, `frrk8s_evpn_remote_vteps` | `vni,vrf` | L2 MAC, ARP/ND and known remote-VTEP occupancy gauges |

The default collector adds one `show evpn vni json` read per scrape, including on relays
without local VNIs. A known zero-MAC L2 VNI still has inventory. L3 counts describe router
MACs/next hops and remote VTEPs are `"n/a"`: emit inventory only, never zero or `-1` for these
counts. MAC occupancy excludes AUTO-only entries and is not a learning-event rate.
Known VTEPs, VNI inventory and BGP sessions do not prove forwarding; a down device can
remain in VNI inventory.

BFD retains its `peer,vrf` identity limitation: distinct local addresses/interfaces/multihop
sessions can collide. BGP-derived VRF discovery misses BFD-only VRFs. Inspected templates
configure no BFD sessions; bfdd running does not imply a session is expected.

Chunk E ports ES/DF collection from the [archived prototype](https://github.com/dfarrell07/frr-k8s/tree/87f63e17f5d234c03f1b9ddd721f0960b50d1f37/cmd/metrics).
Alert on a segment down and on an ESI without exactly one DF past the agreed allowance.
A DF role change can be valid failover; require the intended local HA policy and complete
participant coverage.

## Failure visibility and deadlines

PR #528 emits the gauge `frrk8s_scrape_success` with `collector` values `bgp`, `bfd`, `evpn`. Each collector
reports 1 only when all its reads and parses succeed, otherwise 0, including a late BFD
counter failure after session samples were emitted. Useful partial observations remain;
empty inventories succeed and missing optional counts stay absent. An EVPN read/parse
failure omits VNI measurements.

Outcomes are scrape-local const metrics with per-collector constant-label descriptors.
`min without (collector) (frrk8s_scrape_success)` gives aggregate health only alongside
checks that all three collector status series are present. Also check target `up` and
registry errors: read/parse success proves neither object coverage nor valid exposition.
HTTP 200 and `/livez` do not establish scrape completeness.

Existing vtysh execution is unbounded and can block the scrape, including its status
response. The status gauge supplies no timeout containment; assess scrape cost and failure
behavior on the selected image.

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

Run `/frr-metrics` in a separate container from `frr:embedded`, through its tini entrypoint.
Preserve image vtysh.conf, libraries and users. Qualify non-root `frr`, no capabilities,
read-only root and required socket/config mounts under rootful RHEL 10 SELinux.
Host networking permits binding directly to host loopback.

Socket access grants daemon configuration access even through a read-only mount.
Derive permissions from the image; independent `:Z` relabels break sharing. Do not copy
router privilege or disable SELinux.

## Interim exporter from the embedded 4.22 image

The embedded 4.22 image contains standalone `/frr-metrics`, serving HTTP on
`127.0.0.1:7573` with configurable bind/port/path. Its BGP/BFD names and labels match 5.x;
it lacks #528's additions.

## Concrete EGA integration work

The unused metrics unit expects the wrong binary/unit path. `evpn_monitoring` recognizes
`frr-exporter.service`, otherwise starts legacy Podman; a rename alone can create two exporters.

- Drive `frr-metrics.service` from the `frr_exporter` switch and remove the legacy
  `frr-exporter.service` and `frr_exporter` container resources. Stop owning services before
  container removal so restart policies cannot recreate them.
- Replace socket-directory chmods in monitoring and all router roles with image-owned permissions.
- Disable persistently across router restart/reboot and clear overrides on re-enable.
  Cover teardown and redeploy on every production group; the baseline teardown removes
  exporters only on-prem.
- Test configuration-triggered router restarts. The handler's fallback uses `frr_image`,
  which cannot establish same-image pairing.

## Proposed units, ownership and e2e checks

- Install the image-owned `frr-metrics.service` with
  `frr-container.service.wants/frr-metrics.service`, `BindsTo=` and `After=`.
  `After=` alone supplies neither readiness nor restart propagation.
- Replace router `RuntimeDirectory=`/mode `0777` with tmpfiles
  `d /run/frr 0750 998 997`, after reserving/checking host IDs. Tmpfiles creates `var_run_t`,
  so a shared SELinux label is still required. Private `:Z` blocks a confined peer;
  shared `:z` needs tighter ownership or qualified shared MCS labels. Never `label=disable`.
- Mask the vendor `/usr/lib` metrics unit when disabled. A regular legacy unit in `/etc`
  can block masking and needs deliberate migration.
- On rootful RHEL 10 with SELinux enforcing, test socket access, router stop/restart/crash,
  deleted directory/inode recovery, configuration-triggered restart, reboot, disable,
  re-enable, teardown and redeploy. Match the router container exactly: `name=frr` also
  matches `frr-metrics`. `/livez` is not scrape completeness.

## Scraping, expectations, dashboards and rules

Keep target down, collection failed, object missing and object down distinct. Zero
comparisons miss absent series; required missing counts remain unknown. Scope joins to the
intended source and match VNIs by appliance/VRF/VNI so duplicate names cannot hide failure.

For chunk B, VXLAN/WireGuard operstate `unknown` can carry traffic, so `node_network_up=0`
alone is not a failure. Interface bytes are not a BUM counter.

The image node-exporter has no textfile collector configured. Chunk D needs its textfile
mount/flag and freshness check; AWS state/traffic metrics do not supply on-prem latency.
Measure alert latency as protocol detection + scrape/evaluation + `for:` + notification
delay, separately from HA failover. Test counter resets/gaps and live rule reloads;
promtool cannot test reload behavior.

## Scrape-path evidence

No scrape stack is selected. Cluster frr-k8s ServiceMonitors do not discover appliances;
API availability alone does not establish a supported appliance scrape path.
The selected stack must load the plan's Prometheus rules and Grafana dashboards,
including a CloudWatch data source for chunk C.
