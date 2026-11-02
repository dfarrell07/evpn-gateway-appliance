# FRR metrics and observability plan (CORENET-7504)

This is an implementation proposal and source investigation for
[CORENET-7504](https://redhat.atlassian.net/browse/CORENET-7504), first checked
2026-10-22 and refreshed 2026-11-02; dated rows say when they were checked. Its
acceptance criteria cover dashboards and alerts for the complete EVPN solution;
making an exporter work on a standalone FRR is the first enabling change, not the
whole story.

Code in flight, all unmerged and unreleased (see [status](#status-and-next-steps)):

- Slice 1 upstream: [#518](https://github.com/metallb/frr-k8s/issues/518) and
  [#519](https://github.com/metallb/frr-k8s/pull/519), one commit
  [`9a0eec0`](https://github.com/dfarrell07/frr-k8s/commit/9a0eec00fbc8830c92eea718b28b03557b8e6e83)
  on upstream main `6be1ff9` ([details](frr-metrics-details.md#first-patch-as-submitted)). The lead
  maintainer called it isolated enough but wants no further divergence. It has no formal
  approval, and whether to use it is open ([options](#exporter-options)).

This document does not approve payload, endpoint exposure or support decisions.
[Decisions 10 and 16](kickoff-decisions.md#decisions-at-a-glance) retain their existing
status until accountable-owner approval is recorded. Read the controlling [metrics
contract](pipeline-spec.md#metrics-corenet-74997504), [Containerfile
contract](containerfile-refactor-spec.md) and [source-audit lifecycle and exposure
findings](source-audit.md#1-security--identity-findings) with this plan.

## Status and next steps

As of 2026-11-02:

| Work | State | Blocked on |
| --- | --- | --- |
| Slice 1, `--disable-metrics-auth` (upstream #518, #519) | Open; review comments applied, +18/−3; behind main. On 2026-11-02 the lead maintainer called it isolated enough but asked that it not grow branches; no formal approval yet | Choosing an [exporter option](#exporter-options) |
| Lifecycle WIP ([`f62448f`](https://github.com/dfarrell07/frr-k8s/blob/f62448fab424fd46abf61787bd7b0cd30dbd436e/cmd/metrics/exporter.go) in the fork) | Unmerged; `main` split into `run`/`serve` with listener cleanup on TLS failure, plus the [adjacent findings](frr-metrics-details.md#adjacent-findings-to-handle-separately); focused tests pass, full CI, CLI subprocess cancellation and appliance qualification remain | Splitting into upstream-sized changes |
| Minimal upstream SIGTERM and vtysh stderr fixes | Fork branches [`metrics-sigterm-shutdown`](https://github.com/dfarrell07/frr-k8s/commit/23d4584aa414740a2f297cf92dd33a2ba9a74dff) and [`metrics-vtysh-stderr`](https://github.com/dfarrell07/frr-k8s/commit/917970c203eb3df630ca19bbedb8028aeaa63de3) (2026-10-27), each one commit on main `58664da` with tests; `make test` and lint pass | Submission ([order](#asks-and-upstream-order)) |
| Interim exporter from the pinned 4.22 FRR image | Checked live: works without a cluster on loopback HTTP; for development and e2e only until accepted | Decision 16 (interim source), decision 10 (payload), Product Security |
| Standalone reference exporter ([`frr-metrics-exporter`](https://github.com/dfarrell07/frr-metrics-exporter), a prototype outside this repository) | Emits the slice 2 to 4 series from real FRR 10.4.3 and 10.6.2 output: per-family BGP prefixes, full BFD identity, EVPN VNI and L2 occupancy, collector status; tests use real captures; `make smoke` runs two FRR containers | One of the [options](#exporter-options) and a source of fixtures and tests; decision 10's 2026-10-01 direction names the Red Hat–built `frr-metrics` |
| Image exporter unit and router-unit fixes | Design; unit directives checked rootless on a Fedora host | A draft PR can open now; merging waits on the interim decision, socket-directory hardening and a rootful test on the appliance |
| Collection migration, teardown, e2e scrape | Design | 7499/7504 split; EGA #23 landing |
| BGP, EVPN and interface rules and dashboards | Drafts on [`corenet-7504-monitoring-drafts`](https://github.com/dfarrell07/evpn-gateway-appliance/tree/corenet-7504-monitoring-drafts/monitoring) pass promtool (mutation-checked tests, plus a test that feeds real exporter output through the rules). 2026-11-02: added EVPN prefixes, expected VNIs, remote VTEPs and collector failure, on local `52b4b94` (the fork copy, `2173e1f`, predates them until it is pushed). They assume a separate `ega-frr-metrics` job emitting the proposed `frrk8s_*` names | Nothing blocks a source PR (job labels parameterized); deployment needs the scrape location; PM answer on Grafana versus Perses |
| VNI/MAC, VTEP and DF views and alerts | VNI, MAC and VTEP rules and panels are drafted against the proposed `frrk8s_evpn_*` series; DF not started | An approved EVPN data source ([options](#exporter-options)); decision 16; DF also needs CORENET-7502 |
| DX, VPN and latency | Not started | AWS metric source and an owner |

Critical path: the VNI/MAC and VTEP/DF criteria need an approved EVPN data source
([options](#exporter-options)). Proposed split (ask 2) so part of the story can close earlier: BGP, BFD and
interface views and alerts on the interim exporter; EVPN VNI/MAC, VTEP and DF; and AWS
DX, VPN and latency with its own owner.

Next:

1. Take the [asks](#asks-and-upstream-order) to their owners in the order listed,
   starting with which [exporter option](#exporter-options) to pursue; that decides
   what happens to #519 (ask 8). Submit the SIGTERM fix upstream and then the vtysh
   stderr fix.
2. Open a draft EGA PR for the [image unit](frr-metrics-details.md#proposed-units-ownership-and-e2e-checks)
   and its smoke scrape.
3. Open a source PR for the [BGP, EVPN and interface
   rules](#rules-and-dashboards-buildable-now) with a promtool gate.

Picking this up:

- Requirements are the Jira acceptance criteria of CORENET-7504 (the plan's tables paraphrase
  them). Two, added 2026-10-30, name the "frr-k8s metrics binary"; upstream and Red Hat builds are both that binary.
- The alert drafts keep working with the proposed BFD labels (`local`, `interface`, `multihop`);
  `EGABfdSessionFlapping` alerts would carry them. Unaddressed criteria: DF (needs
  EVPN multihoming) and DX, VPN, latency and bandwidth (needs the AWS source and an owner).
- Verify with promtool 3.5.0 as in the drafts README. The Markdown gate (`make check
  OFFLINE=1`) needs `markdownlint-cli2`, which some hosts lack.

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
| Out-of-tree exporter importing `cmd/metrics/collector` | `frrk8s_*` names and shared collector code, with no upstream support promise | An image; no API stability guarantee; moving `internal/frr/parse.go` upstream to drop the Kubernetes modules (checked) |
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

## Requirements and scope

On 2026-11-02 the story is assigned and In Progress, with no subtasks or issue links. On 2026-10-30 its criteria gained "Replace the legacy FRR exporter with the frr-k8s metrics binary" (moved from [CORENET-7499](https://redhat.atlassian.net/browse/CORENET-7499)) and "Expose required EVPN metrics in frr-k8s metrics binary". [CORENET-7505](https://redhat.atlassian.net/browse/CORENET-7505) says to extract the frr-k8s binary and pin approved images. None of these makes an upstream binary a supported Red Hat build.

| 7504 acceptance area | Existing source or candidate | Work needed |
| --- | --- | --- |
| Appliance, VLAN and tunnel status | node-exporter interface counters/state; optional systemd collector | Deploy the selected build with explicit access controls; qualify interface/service meanings and map them to deployed resources |
| BGP sessions, prefix counts, route churn | `frr-metrics` BGP collector | Standalone operation and collection-failure visibility; additive address-family metrics; label UPDATE rates as message activity unless route-event instrumentation is added |
| VNI and MAC learning behavior | FRR zebra EVPN JSON | New EVPN collector, bounded labels and migration tests; aggregate MAC count is occupancy, not learning-event rate |
| DX, VPN, BFD, latency and bandwidth | Existing BFD collector; node-exporter; AWS CloudWatch | Qualify BFD; choose the AWS integration and latency measurement source with the story owner; interface bytes are not a latency or capacity measurement |
| BGP, VTEP, BFD, transport and DF alerts | Existing session state plus proposed EVPN data, declared expectations and external transport data | Define failure semantics, missing-data handling, controlled fault tests and notification delivery |
| Replace the legacy exporter; expose EVPN metrics (both name the frr-k8s binary) | `frr_exporter` today | An [exporter option](#exporter-options); one without the binary needs these reworded |

Decision 1 (review direction 2026-10-01; owner and Jira correction pending) covers
correcting 7504's VNI/MAC criterion; fold the
"MAC occupancy as the learning view" and "UPDATE rate as churn" clarifications into
that edit. Exporter lifecycle and TLS hardening below improve 5.x production use;
propose tracking them with CORENET-7511 (hardening). They do not gate rule and dashboard
authoring, but the appliance slice (7) requires them before it deploys a TLS-serving 5.x exporter (the 4.22 interim has no TLS or certificate watcher).

If the flag is used, keep that change small enough to review independently: explicit standalone authentication selection, tests and documentation. It should not introduce an appliance-specific controller, build another image distribution, change Kubernetes defaults, or require a running cluster.

## Where metrics are scraped and shown

| Option | Fit | Main risk |
| --- | --- | --- |
| User-workload `ServiceMonitor` with manual endpoints, Perses dashboards, `PrometheusRule` alerts | Only in-cluster path without unsupported objects, though the external-endpoint pattern is undocumented; appliance series are queryable with cluster frr-k8s and OVN-K series through Thanos Querier; `ServiceMonitor` TLS takes a CA, server name and client certificate from Secrets, fitting native mTLS | External-endpoint pattern support unconfirmed; manual endpoints and extra RBAC; joins with platform series need `namespacesWithoutLabelEnforcement`; the scrape can ride the transport it monitors |
| COO MonitoringStack with `ScrapeConfig` static targets | Documented stack with full TLS options | A second Prometheus and Alertmanager to own; `ScrapeConfig` is `v1alpha1` and undocumented; dashboards need a separate data source and cannot join cluster series |
| ACM observability on top of the first option | Multicluster view and retention; a shipped Grafana for custom dashboards | Requires ACM; no external scraping of its own; allowlist upkeep |
| Push from the appliance to a COO receiver | Exporter stays on loopback | Adds an agent to the appliance payload (decision 10) and an exposed, authenticated receiver |
| Separate Prometheus and Grafana host | Not evaluated | A new component to own, outside the console and alerting |
| Customer-run monitoring | Not evaluated | Only sample configuration ships; integration untested |

The first option is the least-change candidate and the COO MonitoringStack the next if
Monitoring says the external-endpoint pattern is unsupported; no owner has decided. Keep the rule and dashboard sources independent of that choice. Whatever
scrapes the appliance needs an "appliance unreachable" signal distinct from "transport
down", because the scrape path may cross the DX or VPN link it reports on.

The story title says "Grafana dashboards". Ask the PM whether that means Grafana JSON specifically, or Perses with Grafana JSON as an export. Ask the OpenShift Monitoring team: (a) is a user-namespace `ServiceMonitor` on manual endpoints for off-cluster IPs supported on 4.22 and later; (b) is user-workload `ScrapeConfig` or an additional-scrape-config field on any roadmap; (c) is COO `monitoring.rhobs/v1alpha1` `ScrapeConfig` supported, and from which COO version; (d) is `namespacesWithoutLabelEnforcement` the recommended way to join appliance and frr-k8s series; (e) which Perses data source and RBAC should non-admin viewers use.

## Rules and dashboards buildable now

The BGP, BFD and interface layers can be written now against the series the 4.22
and 5.x exporters share and node-exporter's default `netclass`/`netdev` collectors.

Drafts on
[`corenet-7504-monitoring-drafts`](https://github.com/dfarrell07/evpn-gateway-appliance/tree/corenet-7504-monitoring-drafts/monitoring)
(22 alerts in 23 rules, 9 recording rules, 32 panel queries and 20 `promtool test rules`
cases; 46 of 48 hand-made single mutations were caught on 2026-10-29, before the EVPN additions) pass `promtool check rules --lint=all
--lint-fatal` and `promtool test rules` with promtool 3.5.0 (rechecked 2026-11-02). The
cases cover healthy operation with VXLAN in `unknown`, missing inventory, exporter down
and missing targets, BGP series missing while `up == 1`, unpaired and paired failover
and recovery, maintenance, intentional removal, counter resets, BFD and BGP correlation,
prefix limits, and interfaces flapping between down states. Alert names, job names,
inventory series and thresholds are proposals; the drafts' `monitoring/README.md` records the inventory schema. They assume a separate `ega-frr-metrics` job emitting the proposed `frrk8s_*` names: three alerts and two panels hardcode that job, and frr-k8s emits none of the per-family, EVPN or status series yet. In the lab a down device stayed listed in `show evpn vni`, so `EGAEvpnVniMissing` means unconfigured or deleted.

| Layer | Buildable now | Waits for |
| --- | --- | --- |
| Appliance, VLAN, tunnel | `up`, uptime, `node_network_info` operstate, carrier changes, throughput, errors/drops (`node_network_{receive,transmit}_{errs,drop}_total`), MTU for the role's devices (`vxlan{10000+vlan}`, `br-vni*`, `trunk.*`, `wg0` in development) | systemd collector for service state; a selected per-tunnel IPsec source |
| BGP, prefixes, churn | Session state, expected-versus-up, prefix gauges (all families summed), UPDATE rates as a churn proxy, OPEN and sent-NOTIFICATION counters as re-establishment indicators | Per-family prefixes (slice 3); owner acceptance of UPDATE rate as churn |
| VNI and MAC | Per-VNI VXLAN device traffic and inventory from node-exporter | VNI, MAC/ARP occupancy and remote VTEPs (slice 4), or the node-exporter textfile option (for example from `show evpn vni json`; kickoff-decisions lists `vtysh`/`bridge fdb` textfile series as an option, decision 16) |
| BFD, DX, VPN, latency | BFD state, down events and packet rates where a session is declared | BFD identity fix before trusting values; CloudWatch for DX/VPN; a latency source |
| Alerts | Exporter down or missing target, inventory missing, BGP series missing, gather errors, expected session down or missing, flapping, zero accepted prefixes where expected, gated BFD, interface down or missing, node collector failure; drafted but needing proposed series: collector failed, zero EVPN prefixes, VNI missing, no remote VTEP | Appliance unreachable (scrape-path choice); DF/ES and transport alerts |

## Implementation sequence and validation

Each slice needs its own evidence and stays separately reviewable; the rows are
dependencies, not one serial PR. Metric contracts and dashboards can proceed while the
standalone fix is in upstream review, and downstream build and runtime canaries can
start after slice 1 (or [an alternative](#exporter-options)), the SIGTERM fix and an approved access path. Slices 2 to 6 assume the exporter stays frr-k8s; with another option they become that exporter's own work and slice 6 its build path. Full 7504 acceptance needs every
acceptance area with role applicability explicit; disabling a collector does not waive
a criterion, and churn and latency need a measured source or an owner-approved
clarification.

| Slice | Repository / concrete change | Required evidence |
| --- | --- | --- |
| 1. Standalone serving | frr-k8s, or [an alternative](#exporter-options): explicit opt-out from Kubernetes auth, unchanged default TLS/auth, CLI documentation | No service-account mount, no Kubernetes environment, nonexistent kubeconfig: standalone TLS scrape succeeds; default mode still fails; bad cluster credentials never bypass auth |
| 2. Reliable collection | frr-k8s: status/duration, explicit BFD identity/compatibility, native scrape admission and bounded CLI execution; reuse #507 if merged and evaluate bulk BFD queries | Command/parse failure, duplicate identity and timeout visible; empty success distinct; BFD-only VRF covered; partial BFD read handled; total multi-query budget, excess scrapes and recovery tested; no stranded CLI child/pipe wait; existing status-controller behavior preserved |
| 3. EVPN prefixes | frr-k8s: retain per-family neighbor values and add gauges without changing legacy aggregates | IPv4/IPv6/EVPN-only and mixed sessions; existing metric fixtures unchanged; down/unnegotiated family with absent advertised count; family disappearance, parse errors and peer resets covered |
| 4. L2 VNI/MAC observations | frr-k8s: optional zebra EVPN collector with typed summary parsing and bounded labels | Empty/disabled EVPN, zero-MAC VNI, mixed L2/L3, `n/a`, unknown fields/commands, malformed JSON, disappearing VNI, scale/command budget |
| 5. Local ES/DF and VTEP membership | frr-k8s, and FRRouting only if the agreed semantics require missing daemon data | Local/remote/bypass ES, active/down, DF failover, missing participant, bounded peer labels; no claim that membership proves reachability |
| 6. Red Hat delivery | openshift/frr release branch and its native build pipeline | Upstream source carried downstream; actual built image exposes flags/series and passes architecture/FIPS checks; image publication/digest resolved |
| 7. Appliance/collection | EGA: selected runtime units and role migration, explicit endpoint policy and scrape wiring; requires the exporter lifecycle fixes described above | Approved scraper access path; certificate-watcher failure and blocked-query shutdown/cleanup verified; installed collection paired with image; SELinux-enforcing boot/restart/reboot/upgrade/rollback, registry-unavailable runtime and real BGP/BFD series (EVPN series once slices 4 to 6 land) |
| 8. Complete 7504 | EGA dashboard/rule sources (the BGP, BFD and interface ones can start now) and selected AWS/probe integration | Every acceptance area has a measured source; promtool fixtures, live dashboard state changes, failure injection, recovery and delivered notifications |

## Asks and upstream order

Proposed upstream order if frr-k8s is pursued (the bug fixes stand either way), each with its own issue:

1. The SIGTERM fix ([adjacent findings](frr-metrics-details.md#adjacent-findings-to-handle-separately)); it
   touches `exporter.go`, so rebase #519 after it if it continues.
2. The vtysh stderr fix, after or rebased onto #507, which edits the same file.
3. Slice 2: additive per-collector status and duration gauges, then command deadlines
   and admission control; BFD identity needs agreement first because it changes
   existing series.
4. An EVPN metrics issue against that design's TBD section, referencing #513.

Asks, in priority order. Owners in [kickoff-decisions.md](kickoff-decisions.md) are
proposed, not accountable, so route each through the 7504 assignee; decision 16's
proposed owner includes the 7504 owner.

1. **Decision 16 owner (Networking, owner pending):** which [exporter options](#exporter-options)
   to pursue; whether the pinned 4.22 `frr-metrics` on host loopback is the interim source
   for development and e2e; then the metric contract, including VTEP and DF/HA semantics.
2. **Epic owner (CORENET-7498):** propose that CORENET-7499 (assigned, In Progress) takes
   the role swap and teardown while 7504 takes the image unit, e2e scrape, rules and
   dashboards, and confirm the three-way 7504 split in the status section.
3. **PM:** the [Grafana question](#where-metrics-are-scraped-and-shown); the decision 1
   Jira correction for the VNI/MAC criterion; and an owner for BFD configuration and for
   AWS DX/VPN metrics.
4. **Product Security:** whether an unauthenticated plain-HTTP loopback exporter is acceptable at GA or only before it (and for node-exporter); the [interim payload questions](frr-metrics-details.md#interim-exporter-from-the-embedded-422-image) (CPE, errata, SBOM, FIPS) and who re-pins it; whether exporter-held full vtysh control is acceptable; the access model; and whether tenant VRF and VTEP labels need data classification before user-workload monitoring.
5. **OpenShift Monitoring:** the five questions in
   [where metrics are scraped](#where-metrics-are-scraped-and-shown).
6. **Decision 10 owner:** accept the payload of the chosen option (4.22 image, 5.x build or
   other).
7. **openshift/frr owners:** which 5.x branches carry slice 1 (if chosen) and the bug
   fixes, and whether `release-5.1` still takes syncs from main.
8. **frr-k8s maintainers (#519):** after ask 1, tell them what the appliance needs beyond
   frr-k8s, then finish or close #519 and ask whether the cluster side wants EVPN metrics.
9. **Network and security:** the scrape path to each appliance (in-band or management),
   certificate issuance and CA ownership, key storage on bootc, rotation and revocation, who can read
   the client-certificate Secret, and the AWS metric source, credentials and latency
   measurement.
