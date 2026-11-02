# FRR metrics and observability plan (CORENET-7504)

[CORENET-7504](https://redhat.atlassian.net/browse/CORENET-7504) asks for dashboards and
alerts covering the whole EVPN gateway appliance (EGA). This plan says where that work
stands and what owners need to decide. Checked 2026-10-22, refreshed 2026-11-02; the
[details](frr-metrics-details.md) hold the evidence and implementation notes.

- **Decided:** nothing here. Decisions 10 (FRR payload) and 16 (metric source) in
  [kickoff-decisions.md](kickoff-decisions.md#decisions-at-a-glance) keep their status until an
  accountable owner approves.
- **Open:** which [exporter](#exporter-options) to use, and [what scrapes the
  appliance](#where-metrics-are-scraped-and-shown).
- **Needed:** the [asks](#asks-and-upstream-order), starting with the exporter choice.

"Slice N" is a row of the [slice table](#implementation-slices) and "ask N" an item in the
[asks](#asks-and-upstream-order). Read this with the [metrics
contract](pipeline-spec.md#metrics-corenet-74997504), the [Containerfile
contract](containerfile-refactor-spec.md) and the [source-audit
findings](source-audit.md#1-security--identity-findings).

## Status and next steps

As of 2026-11-02:

| Work | State | Waiting on |
| --- | --- | --- |
| Slice 1: `--disable-metrics-auth` ([#518](https://github.com/metallb/frr-k8s/issues/518), [#519](https://github.com/metallb/frr-k8s/pull/519)) | Open, unmerged. On 2026-11-02 the lead maintainer called it isolated enough but asked that it not grow branches; no formal approval | The exporter choice |
| Upstream SIGTERM and vtysh stderr fixes | Fork commits [`23d4584`](https://github.com/dfarrell07/frr-k8s/commit/23d4584aa414740a2f297cf92dd33a2ba9a74dff) and [`917970c`](https://github.com/dfarrell07/frr-k8s/commit/917970c203eb3df630ca19bbedb8028aeaa63de3), with tests | Submission ([order](#asks-and-upstream-order)) |
| Lifecycle rework | Fork WIP [`f62448f`](https://github.com/dfarrell07/frr-k8s/blob/f62448fab424fd46abf61787bd7b0cd30dbd436e/cmd/metrics/exporter.go); focused tests pass, full CI and appliance qualification remain ([findings](frr-metrics-details.md#adjacent-findings-to-handle-separately)) | Splitting into upstream-sized changes |
| Pinned 4.22 exporter as an interim | Runs without a cluster on loopback HTTP; for development and e2e only until accepted ([details](frr-metrics-details.md#interim-exporter-from-the-embedded-422-image)) | Decisions 16 and 10; Product Security |
| Reference exporter ([`frr-metrics-exporter`](https://github.com/dfarrell07/frr-metrics-exporter), outside this repository) | Prototype emitting the slice 2 to 4 series from real FRR 10.4.3 and 10.6.2 output; one of the options, and a source of fixtures and tests | The exporter choice |
| Image unit and router-unit fixes | [Design](frr-metrics-details.md#proposed-units-ownership-and-e2e-checks); directives checked rootless on Fedora | A draft PR can open now; merging waits on the interim decision, socket-directory hardening and a rootful test |
| Collection migration, teardown, e2e scrape | Design | Ask 2; EGA #23 landing |
| Rules and dashboards | [Drafts](#rules-and-dashboards-buildable-now) pass promtool | A source PR can open now; deployment needs the scrape path and the PM's Grafana answer |
| VNI/MAC, VTEP and DF views and alerts | VNI, MAC and VTEP drafted against proposed series; DF not started | An EVPN data source; DF also needs CORENET-7502 |
| DX, VPN and latency | Not started | An AWS metric source and an owner |

Next:

1. Take the [asks](#asks-and-upstream-order) to their owners, starting with the exporter choice,
   which decides what happens to #519 (ask 8).
2. Submit the SIGTERM fix upstream, then the vtysh stderr fix.
3. Open a draft EGA PR for the
   [image unit](frr-metrics-details.md#proposed-units-ownership-and-e2e-checks) and its smoke scrape.
4. Open a source PR for the [rules](#rules-and-dashboards-buildable-now) with a promtool gate.

## Exporter options

On #519 the lead maintainer [first doubted](https://github.com/metallb/frr-k8s/pull/519#issuecomment-6471321217) that frr-k8s should distribute `frr-metrics` outside the project, [fearing](https://github.com/metallb/frr-k8s/pull/519#issuecomment-6491861827) a different FRR configuration or metric set adding branches its CI cannot test. An EGA teammate answered that no divergence is expected and a shared project is the alternative if they do diverge. The [reply on 2026-11-02](https://github.com/metallb/frr-k8s/pull/519#issuecomment-6578427404):

> Fair enough. This is isolated enough, but I'd really like avoid it to become a nest of ifs to support both use cases. So if any extra divergence may arise, I'd strongly suggest to go with your implementation (and what we do here is simple enough) or to rely on something like [`tynany/frr_exporter`](https://github.com/tynany/frr_exporter)

The reply adds that frr-k8s discarded `frr_exporter` only to keep MetalLB's metrics format. It answers "no divergence", while the [checks below](#what-the-2026-11-02-checks-add) found signals that frr-k8s does not emit (ask 8).

All of these are open, and no option is preferred here. They combine: BGP and BFD can come from one and the remaining signals from another. The choice belongs to the decision 10 and 16 owners. 7505 and two 7504 criteria name the frr-k8s binary, so an option without it needs those reworded.

| Option | What it gives | What it needs |
| --- | --- | --- |
| Flag in frr-k8s (#519) | Red Hat–built binary, the Jira wording, the same series as the cluster side | A 5.x image carrying the flag; an [access path](frr-metrics-details.md#access-model-beyond-the-first-patch), since it has server TLS but no client auth; other signals from elsewhere, to avoid the maintainer's "nest of ifs" |
| Pinned 4.22 `frr-metrics` | Available now, with no upstream change | [Acceptance beyond development and e2e](frr-metrics-details.md#interim-exporter-from-the-embedded-422-image); plain HTTP on loopback; no EVPN |
| EVPN collector in frr-k8s | EVPN series shared with the cluster side, under the "TBD." Metrics section of frr-k8s's EVPN design | A stated cluster-side need; an upstream issue; a path into 5.1 (ask 7). Appliance-only signals stay elsewhere |
| Downstream carry of the flag | Red Hat–built binary with no upstream dependency | Support terms under decision 10; carry and rebase cost |
| Node-exporter textfile generator | No new image or listener, one mTLS endpoint, room for any signal; the [metrics contract](pipeline-spec.md#metrics-corenet-74997504) already names this route for EVPN | EGA owns a script and another FRR parser; stale-data alerts; node-exporter hardening |
| Out-of-tree exporter importing `cmd/metrics/collector` | `frrk8s_*` names and shared collector code, with no upstream support promise | An image; no API stability guarantee; moving `internal/frr/parse.go` upstream to drop the Kubernetes modules |
| Standalone [`frr-metrics-exporter`](https://github.com/dfarrell07/frr-metrics-exporter) | Works today against real FRR 10.4.3 and 10.6.2, with room for any signal and no stale files | A new image and release path; its own listener and TLS code to own |
| New shared project for frr-k8s and metallb | Ends the duplication between `frr-tools/metrics` and `cmd/metrics`; raised by both the maintainer and the EGA teammate | Maintainer buy-in, an owner and a prefix-compatibility plan |
| `tynany/frr_exporter` | Existing community project, used by the merged role and the internal prototype; suggested by the maintainer; reads daemon sockets, supports TLS web config, has an optional L2VPN collector | A Red Hat build (not evaluated); a counter coverage check; mapping per-AFI series, labels and states, because the drafts join on frr-k8s's `peer` and `vrf` labels and 0/1 state |

### What the 2026-11-02 checks add

These ran in a container lab on FRR 10.4.3 (10.6.2 too for the template rejection), plus one Go textfile prototype. They do not qualify bootc, RHEL 10 SELinux policy, a FIPS host or AWS.

- **Signals outside frr-k8s.** It emits none of these today: per-family prefix limits, collector status, VNI, MAC and VTEP data, or a data-plane probe.
- **Control-plane series miss forwarding failures.** With VXLAN UDP 4789 dropped, ping lost 100% while the control plane stayed healthy. Only a per-VNI data-plane probe would show this, and no option includes one yet.
- **Textfile route.** The prototype served 36 series through node-exporter v1.9.1 over TLS 1.3 mTLS. A frozen file looks healthy, so it needs an age alert. Three draft alerts go silent if FRR series move to the node-exporter job. Rewriting `web.yml` without its client-auth lines allowed scrapes with no certificate, so that file should be immutable.
- **Reading FRR.** Plain `vtysh` blocks if any daemon is stopped; `vtysh -d <daemon>` isolates each read. `podman exec` runs as root. Direct vty sockets avoid that, but are untested under SELinux on the appliance.
- **Not metrics, for the collection owners.** The cloud and on-prem role templates use `next-hop-unchanged` (relay) and `rt import/export` (VTEPs), which FRR 10.4.3 and 10.6.2 reject with `% Unknown command`; the lab still forwarded traffic. The default `maximum-prefix 1000` took a relay session to `Idle (PfxCt)` at 600 hosts (about two routes per host), so CORENET-7519's 500 and 1000-MAC measurements would reach it too. The templates set no timers under `frr defaults traditional`, so hold is 180 s where the [design PR](https://github.com/openshift/evpn-gateway-appliance/pull/17) says 90 s.

## Requirements

The requirements are the Jira criteria of CORENET-7504, assigned and In Progress on 2026-11-02. On 2026-10-30 they gained "Replace the legacy FRR exporter with the frr-k8s metrics binary" (moved from [CORENET-7499](https://redhat.atlassian.net/browse/CORENET-7499)) and "Expose required EVPN metrics in frr-k8s metrics binary". [CORENET-7505](https://redhat.atlassian.net/browse/CORENET-7505) says to extract the frr-k8s binary and pin approved images. None of these makes an upstream binary a supported Red Hat build.

| 7504 area | Candidate source | Work needed |
| --- | --- | --- |
| Appliance, VLAN and tunnel status | node-exporter; optional systemd collector | Access controls; map interface and service meanings to deployed resources |
| BGP sessions, prefix counts, route churn | A BGP exporter option | Standalone operation, failure visibility and per-family prefixes; UPDATE rate is message activity, not route events |
| VNI and MAC learning | FRR zebra EVPN JSON | An EVPN collector with bounded labels; MAC count is occupancy, not a learning rate |
| DX, VPN, BFD, latency and bandwidth | BFD collector; node-exporter; AWS CloudWatch | Qualify BFD; choose AWS and latency sources with the owner; interface bytes do not measure latency or capacity |
| BGP, VTEP, BFD, transport and DF alerts | Session state, proposed EVPN data, declared expectations, external transport data | Failure semantics, missing-data handling, fault tests and notification delivery |
| Replace the legacy exporter; expose EVPN metrics (both name the frr-k8s binary) | `frr_exporter` today | An [exporter option](#exporter-options) |

Decision 1 (review direction 2026-10-01; owner and Jira correction pending) covers
correcting 7504's VNI/MAC criterion; fold the "MAC occupancy as the learning view" and "UPDATE
rate as churn" clarifications into that edit.

## Where metrics are scraped and shown

[Evidence](frr-metrics-details.md#scrape-path-evidence). No owner has decided; rule and dashboard sources stay independent of this choice.

| Option | Fit | Main risk |
| --- | --- | --- |
| User-workload `ServiceMonitor` with manual endpoints, Perses dashboards, `PrometheusRule` alerts | Only in-cluster path without unsupported objects; queryable with cluster series through Thanos Querier; TLS settings fit native mTLS | The external-endpoint pattern is undocumented and its support unconfirmed; extra RBAC; the scrape can ride the transport it monitors |
| COO MonitoringStack with `ScrapeConfig` static targets | Documented stack with full TLS options | A second Prometheus and Alertmanager to own; `ScrapeConfig` is `v1alpha1` and undocumented; cannot join cluster series |
| ACM observability on top of the first option | Multicluster view and retention; a shipped Grafana | Requires ACM; no external scraping of its own; allowlist upkeep |
| Push from the appliance to a COO receiver | Exporter stays on loopback | An agent in the appliance payload (decision 10) and an exposed, authenticated receiver |
| Separate Prometheus and Grafana host | Not evaluated | A new component to own, outside the console and alerting |
| Customer-run monitoring | Not evaluated | Only sample configuration ships; integration untested |

The first option is the least-change candidate and the COO MonitoringStack the next if
Monitoring says the external-endpoint pattern is unsupported. Whatever scrapes the appliance
needs an "appliance unreachable" signal distinct from "transport down", because the scrape
path may cross the DX or VPN link it reports on.

Questions for OpenShift Monitoring (ask 5):

- (a) Is a user-namespace `ServiceMonitor` on manual endpoints for off-cluster IPs supported on 4.22 and later?
- (b) Is user-workload `ScrapeConfig` or an additional-scrape-config field on any roadmap?
- (c) Is COO `monitoring.rhobs/v1alpha1` `ScrapeConfig` supported, and from which COO version?
- (d) Is `namespacesWithoutLabelEnforcement` the recommended way to join appliance and frr-k8s series?
- (e) Which Perses data source and RBAC should non-admin viewers use?

## Rules and dashboards buildable now

[Drafts](https://github.com/dfarrell07/evpn-gateway-appliance/tree/corenet-7504-monitoring-drafts/monitoring)
(22 alerts in 23 rules, 9 recording rules, 32 panel queries, 20 promtool test cases) pass
`promtool check rules` and `promtool test rules` at promtool 3.5.0 on local `52b4b94`; the fork
copy, `2173e1f`, lacks the 2026-11-02 EVPN additions until it is pushed. Names and thresholds
are proposals. The drafts assume a separate `ega-frr-metrics` job emitting the proposed
`frrk8s_*` names, and frr-k8s emits none of the per-family, EVPN or status series yet
([what shapes them](frr-metrics-details.md#facts-that-shape-the-rules)).

| Layer | Buildable now | Waits for |
| --- | --- | --- |
| Appliance, VLAN, tunnel | `up`, uptime, `node_network_info` operstate, carrier changes, throughput, errors/drops (`node_network_{receive,transmit}_{errs,drop}_total`), MTU | systemd collector for service state; a per-tunnel IPsec source |
| BGP, prefixes, churn | Session state, expected-versus-up, summed prefix gauges, UPDATE rates as a churn proxy, OPEN and sent-NOTIFICATION counters | Per-family prefixes (slice 3); owner acceptance of UPDATE rate as churn |
| VNI and MAC | Per-VNI VXLAN device traffic and inventory from node-exporter | Occupancy and remote VTEPs from slice 4 or the textfile option (decision 16) |
| BFD, DX, VPN, latency | BFD state, down events and packet rates where a session is declared | BFD identity fix; CloudWatch for DX/VPN; a latency source |
| Alerts | Exporter down or missing target, inventory missing, BGP series missing, gather errors, expected session down or missing, flapping, zero accepted prefixes, gated BFD, interface down or missing, node collector failure. Drafted but needing proposed series: collector failed, zero EVPN prefixes, VNI missing, no remote VTEP | Appliance unreachable (scrape-path choice); DF/ES and transport alerts |

## Implementation slices

Slices are dependencies, not one serial PR. Rules and dashboards can proceed while the
standalone fix is in review. Slices 2 to 6 assume the exporter stays frr-k8s; with another
option they become that exporter's own work and slice 6 its build path. Full 7504 acceptance
needs every area above, and churn and latency need a measured source or an owner-approved
clarification. [Required evidence per slice](frr-metrics-details.md#required-evidence-per-slice).

| Slice | Where | Change |
| --- | --- | --- |
| 1. Standalone serving | frr-k8s, or [another option](#exporter-options) | Explicit opt-out from Kubernetes auth, unchanged default TLS/auth, CLI documentation |
| 2. Reliable collection | frr-k8s | Status and duration series, explicit BFD identity, scrape admission and bounded CLI execution |
| 3. EVPN prefixes | frr-k8s | Per-family gauges without changing legacy aggregates |
| 4. L2 VNI/MAC observations | frr-k8s | Optional zebra EVPN collector with typed parsing and bounded labels |
| 5. Local ES/DF and VTEP membership | frr-k8s; FRRouting only if needed | Series once semantics are agreed; needs CORENET-7502 for DF |
| 6. Red Hat delivery | openshift/frr release branch | Upstream source carried downstream; built image verified |
| 7. Appliance and collection | EGA | Runtime units, role migration, endpoint policy and scrape wiring; a TLS-serving 5.x exporter needs the lifecycle fixes first (propose tracking them with CORENET-7511) |
| 8. Complete 7504 | EGA | Dashboard and rule sources, plus the chosen AWS and probe integration |

## Asks and upstream order

Asks, in priority order. Owners in [kickoff-decisions.md](kickoff-decisions.md) are proposed,
not accountable, so route each through the 7504 assignee.

1. **Decision 16 owner (Networking, owner pending):** which [exporter options](#exporter-options)
   to pursue; whether the pinned 4.22 `frr-metrics` on host loopback is the interim source
   for development and e2e; then the metric contract, including VTEP and DF/HA semantics.
2. **Epic owner (CORENET-7498):** propose that CORENET-7499 (assigned, In Progress) takes
   the role swap and teardown while 7504 takes the image unit, e2e scrape, rules and
   dashboards. Confirm a three-way 7504 split so part can close earlier: BGP, BFD and interface
   views and alerts on the interim exporter; EVPN VNI/MAC, VTEP and DF; and AWS DX, VPN and
   latency with its own owner.
3. **PM:** whether "Grafana dashboards" means Grafana JSON, or Perses with Grafana JSON as an
   export; the decision 1 Jira correction; and an owner for BFD configuration and AWS DX/VPN metrics.
4. **Product Security:** whether an unauthenticated plain-HTTP loopback exporter is acceptable
   at GA or only before it (and for node-exporter); the [interim payload
   questions](frr-metrics-details.md#interim-exporter-from-the-embedded-422-image) (CPE, errata,
   SBOM, FIPS) and who re-pins it; whether exporter-held full vtysh control is acceptable; the
   access model; and whether tenant VRF and VTEP labels need data classification before
   user-workload monitoring.
5. **OpenShift Monitoring:** the [five questions](#where-metrics-are-scraped-and-shown) above.
6. **Decision 10 owner:** accept the payload of the chosen option (4.22 image, 5.x build or other).
7. **openshift/frr owners:** which 5.x branches carry slice 1 (if chosen) and the bug fixes, and
   whether `release-5.1` still takes syncs from main.
8. **frr-k8s maintainers (#519):** after ask 1, tell them what the appliance needs beyond
   frr-k8s, then finish or close #519 and ask whether the cluster side wants EVPN metrics.
9. **Network and security:** the scrape path to each appliance (in-band or management),
   certificate issuance and CA ownership, key storage on bootc, rotation and revocation, who can
   read the client-certificate Secret, and the AWS metric source, credentials and latency
   measurement.

Proposed upstream order if frr-k8s is pursued (the bug fixes stand either way), each with its
own issue:

1. The SIGTERM fix; it touches `exporter.go`, so rebase #519 after it if it continues.
2. The vtysh stderr fix, after or rebased onto #507, which edits the same file.
3. Slice 2: additive status and duration gauges, then command deadlines and admission control;
   BFD identity needs agreement first because it changes existing series.
4. An EVPN metrics issue against the [EVPN design](https://github.com/metallb/frr-k8s/blob/58664da64bb9388afc61009261524d6591b745f7/design/basic-evpn-support.md)'s "TBD." section, referencing #513.
