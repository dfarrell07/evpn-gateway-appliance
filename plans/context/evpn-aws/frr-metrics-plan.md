# FRR metrics and observability plan (CORENET-7504)

This is an implementation proposal and source investigation for
[CORENET-7504](https://redhat.atlassian.net/browse/CORENET-7504), checked 2026-10-22;
the EGA and frr-k8s source revisions, the story record and the
rows dated 2026-10-26 were refreshed then; the slice 1 upstream status was
refreshed 2026-10-27.
Daniel Farrell is the story's current assignee. Its acceptance criteria cover
dashboards and alerts for the complete EVPN solution; making `frr-metrics` work
outside Kubernetes is the first enabling change, not the whole story.

Implementation started in the public fork: [standalone auth, `fdf0421`](https://github.com/dfarrell07/frr-k8s/blob/fdf042173d728d4d93e2764f3a6c422a200059b3/cmd/metrics/exporter.go),
then [certificate/HTTP lifecycle, `c0dc674`](https://github.com/dfarrell07/frr-k8s/blob/c0dc674b04d3f123f33a0ec27c7d2ad03cde7f47/cmd/metrics/exporter.go).
The branch was rechecked 2026-10-26 at [`f62448f`](https://github.com/dfarrell07/frr-k8s/blob/f62448fab424fd46abf61787bd7b0cd30dbd436e/cmd/metrics/exporter.go),
which splits `main` into `run` and `serve`, selects the handler through an
injectable factory, rejects an incomplete certificate/key pair, closes listeners on TLS
setup failure and returns the certificate watcher's result. Focused tests and `go vet`
passed there on Go 1.26.10. These are unmerged, unreleased WIP changes; full upstream CI,
real appliance qualification and CLI subprocess cancellation remain open. The experiment table below records the revision each
probe ran against, and does not claim the isolated probes were repeated at `f62448f`.

Slice 1 alone, the opt-in flag, was proposed upstream on 2026-10-26 as
[metallb/frr-k8s#518](https://github.com/metallb/frr-k8s/issues/518) with draft
[PR #519](https://github.com/metallb/frr-k8s/pull/519); both were revised on 2026-10-27.
The draft is one commit,
[`ae39e72`](https://github.com/dfarrell07/frr-k8s/commit/ae39e72f19deae9c4d4785737bf9b175626cdbc6),
on upstream main `58664da`: a `--disable-metrics-auth` flag (default false), an
error-level message with the bind address and port once TLS is configured,
`newMetricsHandler(disableAuth, handler, filterFactory)` with a table-driven test, a README
section, and `go-logr/logr` moved to a direct `go.mod` requirement, which upstream's
`go mod tidy` check requires. It was scraped with real series from FRR 10.6.2, the chart's
pinned version, with BGP and BFD up. `make test`, golangci-lint and `go mod tidy` passed
locally; the upstream Go jobs await maintainer workflow approval, and the image build
and kind e2e lanes have not run. The issue asks whether maintainers accept standalone
use and whether they prefer a boolean or a `--metrics-auth=kubernetes|none` enum; the PR
offers `MaxRequestsInFlight` here or separately. Maintainers have not replied, so the
approach is not agreed. The WIP branch above holds the lifecycle changes #519
deliberately omits.

This document does not approve payload, endpoint exposure or support decisions.
[Decisions 10 and 16](kickoff-decisions.md#decisions-at-a-glance) retain their
existing status until accountable-owner approval is recorded. Read the controlling
[metrics contract](pipeline-spec.md#metrics-corenet-74997504),
[Containerfile contract](containerfile-refactor-spec.md) and
[source-audit lifecycle and exposure findings](source-audit.md#1-security--identity-findings)
with this plan.

## Status and next steps

As of 2026-10-27:

| Work | State | Blocked on |
| --- | --- | --- |
| Slice 1, `--disable-metrics-auth` (metallb/frr-k8s #518, #519) | Draft, revised; no maintainer reply; CI awaiting workflow approval | frr-k8s maintainers |
| Lifecycle WIP (`f62448f` in the fork) | Unmerged; SIGTERM and vtysh stderr fixes prototyped and tested | Upstream submission ([order](#evidence-and-open-questions)) |
| Interim exporter from the pinned 4.22 FRR image | Checked live: works without a cluster on loopback HTTP | Decision 10 owner; supportability question |
| Appliance unit, collection migration, e2e scrape | Source-level design | 7499/7504 split; #23 landing; router-unit SELinux and runtime-directory fixes |
| BGP, BFD and interface rules and dashboards | Draft rules and promtool cases pass | Scrape location and job labels; PM answer on Grafana versus Perses |
| VNI/MAC, VTEP, DF views and alerts | Not started | EVPN collector (slices 3 to 5); decision 16 |
| DX, VPN and latency | Not started | AWS metric source and owner |

Next, in order: (1) take the [asks](#evidence-and-open-questions) to their owners,
starting with the 7499/7504 split, decision 10's interim payload and the Grafana
question; (2) submit the SIGTERM fix upstream, then the vtysh stderr fix; (3) build
the [interim exporter unit and e2e scrape](#proposed-units-ownership-and-e2e-checks)
once the split is agreed; (4) land the
[BGP, BFD and interface rules](#rules-and-dashboards-buildable-now) with a promtool
gate once the scrape location is chosen; (5) open the slice 2 and EVPN metrics issues
upstream.

## Requirements and scope

On 2026-10-27 the story is assigned to Daniel Farrell, In Progress, and has no
subtasks or issue links. Its comments are automation warnings and progress notes
that link the plan and upstream PRs; they add no requirement. Related requirements:
[CORENET-7499](https://redhat.atlassian.net/browse/CORENET-7499) replaces the legacy
exporter; [CORENET-7505](https://redhat.atlassian.net/browse/CORENET-7505) requires
the frr-k8s binary and pinned inputs. Those requirements do not make an upstream
binary a supported Red Hat build.

| 7504 acceptance area | Existing source or candidate | Work needed |
| --- | --- | --- |
| Appliance, VLAN and tunnel status | node-exporter interface counters/state; optional systemd collector | Deploy the selected build with explicit access controls; qualify interface/service meanings and map them to deployed resources |
| BGP sessions, prefix counts, route churn | `frr-metrics` BGP collector | Standalone operation and collection-failure visibility; additive address-family metrics; label UPDATE rates as message activity unless route-event instrumentation is added |
| VNI and MAC learning behavior | FRR zebra EVPN JSON | New EVPN collector, bounded labels and migration tests; aggregate MAC count is occupancy, not learning-event rate |
| DX, VPN, BFD, latency and bandwidth | Existing BFD collector; node-exporter; AWS CloudWatch | Qualify BFD; choose the AWS integration and latency measurement source with the story owner; interface bytes are not a latency or capacity measurement |
| BGP, VTEP, BFD, transport and DF alerts | Existing session state plus proposed EVPN data, declared expectations and external transport data | Define failure semantics, missing-data handling, controlled fault tests and notification delivery |

Keep the first FRR change small enough to review independently: explicit
standalone authentication selection, tests and documentation. It should not
introduce an appliance-specific controller, build another image distribution,
change Kubernetes defaults, or require a running cluster. Subsequent source work
adds the observability needed to complete the story.

## Source baseline and repository boundaries

These are inspected source revisions, not claims that a build is published or
deployed. All observations below are from 2026-10-22 unless otherwise dated; rows and
paragraphs that cite 2026-10-26 observations say so.

| Repository / revision | What it contains and why it matters |
| --- | --- |
| [`metallb/frr-k8s`, `0d3197bb`](https://github.com/metallb/frr-k8s/tree/0d3197bbe0090b88b4a106c222cc8c5118168138/cmd/metrics) | Upstream Go controller, metrics exporter, status controller and tests. Primary candidate for the standalone and collector changes |
| [`openshift/frr`, `567c9101`](https://github.com/openshift/frr/blob/567c9101668ad51d96feb15ff121d69d6256fc1a/Dockerfile.openshift) | Downstream fork of frr-k8s, despite the name. Builds the Go binaries and installs the RHEL FRR package into the OpenShift image. It is not the FRRouting C daemon repository |
| `openshift/frr` release-5.1 and release-5.2, `567c9101` | Both currently match downstream main. Their exporter file is identical to the inspected upstream file |
| [`openshift/frr` release-4.22, `943578e5`](https://github.com/openshift/frr/blob/943578e55487fc99389a36e0b50ee3e02101050e/cmd/metrics/exporter.go) | Earlier HTTP exporter without native Kubernetes authentication; useful history, not the proposed target fix |
| [`FRRouting/frr` 10.4.3, `6ddbeb5e`](https://github.com/FRRouting/frr/tree/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/zebra) | C daemons and CLI JSON producers. Used to establish candidate EVPN fields. The actual RHEL package may have downstream patches; verify fixtures against the chosen image |
| [`tynany/frr_exporter` v1.12.0, `85392e48`](https://github.com/tynany/frr_exporter/blob/85392e48b7b85c243298f23faf0a92821a7f7a28/collector/bgp.go) | Exporter selected by the merged Ansible role; comparison baseline for coverage lost on replacement |
| Original EGA collection baseline, `5af03731` | Merged collection and source checks; no merged `image/` tree at that revision |
| [EGA main, `43e3188`](https://github.com/openshift/evpn-gateway-appliance/blob/43e3188bafc6b7c02fc45afd6d78220917cf1bdc/image/rhel10/Containerfile) | Image PR #6 merged 2026-10-23 at `be5a2b9a`; the image tree is unchanged at `43e3188` (checked 2026-10-27, after the emulated e2e lane #22 and CI-only changes #13 and #19). It embeds FRR and node-exporter; its metrics unit is not installed/enabled. Source availability does not establish runtime qualification or approval of decisions 10/16 |

Upstream main `58664da` (2026-10-26), the base of #519, has no `cmd/metrics`,
`internal/frr` or `internal/tlsconfig` change since `0d3197bb`. Its `go.mod` keeps
`go 1.26.0` with `toolchain go1.27.3`, and the image builder moved to Go 1.27.3 (#514).
The upstream module uses client-go 0.37.1 and
controller-runtime 0.25.1. Upstream unit integration fixtures select FRR 10.6.2;
that is not qualification against the previously inspected RHEL 10.4.3 payload.
No additional `AGENTS.md` was found in the newly cloned upstream/downstream trees.

The [ART 5.1 input at `7b8eb39d`](https://github.com/openshift-eng/ocp-build-data/blob/7b8eb39dbd3076ac757d0f811b72e7bed9997938/images/ose-frr.yml)
selects the release branch and RHEL 9 build for `openshift5/frr-rhel9`, with a
modification selecting `frr10`. A build-data declaration is not evidence of
customer registry availability. Resolve the actual image only after the change
lands and its build is available. The prior
[binary/FIPS evidence](source-evidence.md#9-payload-platform-and-ocp-test-inputs)
must be repeated for that candidate.

### Files to change or preserve

| Path in frr-k8s / openshift/frr | Role and implementation boundary |
| --- | --- |
| `cmd/metrics/exporter.go` | Flags, handler construction, Prometheus registries, RBAC filter and TLS listener; first patch belongs here |
| `cmd/metrics/collector/{bgp,bfd}.go` and tests | Existing names, types, labels and fixtures; preserve existing series while adding coverage |
| `cmd/metrics/vtysh/{vtysh,bgp,bfd}.go` | Absolute vtysh executable, VRF discovery and local JSON queries; shared with the status controller |
| `internal/frr/parse.go` and tests | Shared parsed neighbor model; retain aggregate prefix values for current consumers while adding family data |
| `internal/tlsconfig/{tlsconfig,tlsopt}.go` | Certificate generation/reload and TLS parameters; `OptFor` also serves controller/statuscleaner code, so test shared-helper changes across callers |
| `cmd/metrics/liveness/` | Local daemon-presence handler; separate from Kubernetes auth and from forwarding health |
| `charts/frr-k8s/templates/{controller,service-monitor}.yaml`, `config/default/frr-k8s_auth_proxy_patch.yaml` | Existing HTTPS, service-account token and probe contract; defaults must remain compatible |
| `e2etests/tests/metrics.go` | Cluster-backed BGP/BFD scrape assertions; useful regression coverage, not a standalone scenario |
| Upstream `Dockerfile`, downstream `Dockerfile.openshift`, `Makefile` | Native build inputs; upstream image build names `cmd/metrics/exporter.go` explicitly, whereas downstream builds the package |

If production code is split into another Go file, update the upstream Dockerfile's
single-file build to build `./cmd/metrics`; otherwise `go build ./cmd/metrics` can
pass locally while the image build omits the new file. Do not change generation,
controller or Helm interfaces just to pass a standalone flag that Kubernetes
deployments do not need.

## Exporter startup and authentication

### Current behavior

The [exporter](https://github.com/metallb/frr-k8s/blob/0d3197bbe0090b88b4a106c222cc8c5118168138/cmd/metrics/exporter.go)
constructs its handler before the TLS server:

```text
main
  newMetricsHandler
    promHandler: BGP + BFD registry and default Go/process metrics
    rbacFilter
      rest.InClusterConfig
      rest.HTTPClientFor
      filters.WithAuthenticationAndAuthorization
  TLS configuration
  ListenAndServeTLS
```

`rest.InClusterConfig()` is unconditional in the baseline. The inherited
`--kubeconfig` flag and `KUBECONFIG` are not used by this auth path. The filter
delegates bearer-token authentication to Kubernetes TokenReview
and authorization to SubjectAccessReview. Its absence of a token is a 401;
an authenticated request without permission is a 403; backend errors fail the
request. The exported `/livez` handler is outside that filter but on the TLS
listener. Standalone FRR queries themselves use no Kubernetes client.

The delegated filter caches authentication for one minute and authorization
allow/deny results for five minutes/30 seconds in the inspected dependency.
Preserve those semantics; a cached allowed scrape does not prove the review API
is reachable. Use fresh tokens/identities or a fresh filter instance when testing
backend failure. A custom `--metrics-path` also changes the non-resource URL
authorized by Kubernetes; existing `/metrics` RBAC does not grant every path.
An invalid token produced 500 in the inspected filter, so tests should preserve
its behavior rather than assume every invalid token returns 401. The synthetic
review-API experiment below does not replace the cluster e2e lane.

[Upstream #409](https://github.com/metallb/frr-k8s/pull/409), merged 2026-03-24 as
`f7fdd2f3`, introduced this native TLS/RBAC path. Current defaults are HTTPS on
`0.0.0.0:9141`, path `/metrics`, TLS 1.3 minimum. A missing certificate pair leads
to an in-memory self-signed certificate. Earlier downstream 4.22 uses plain HTTP
on `127.0.0.1:7573` and no native auth; substituting that binary also changes the
listener/security contract and does not implement the change for the 5.1 target.

### Recommended first patch

Propose `--disable-metrics-auth`, default `false`; spelling remains subject to
upstream review. In `newMetricsHandler`, return the existing Prometheus handler
when explicitly selected, before calling `rbacFilter`. Leave TLS configuration
and its defaults intact. Keep the default startup error when cluster config is
missing and never fall back automatically after configuration/authentication
errors. No new dependency, CRD, API service, kubeconfig or environment probe is
needed for this feature.

Document the option as disabling **Kubernetes authentication and authorization**,
not disabling encryption. A standalone example should set the bind address and
port explicitly and describe how the deployment restricts scraper access. Do not
make `0.0.0.0` the appliance's implicit exposure policy. Do not add a Helm option
that defaults cluster deployments to unauthenticated scraping.

Prefer a small explicit parameter for handler selection, with tests of the auth
branch and a substituted filter factory only if needed to test it cleanly. Keep
the existing collector constructors and metric registry semantics in this patch.
An operator-visible indication of disabled auth is useful, but the exporter
currently selects error-level logging: a new `level.Warn` startup message would
be filtered. Address that deliberately without logging tokens or hiding the
mode behind an ineffective warning. #519 logs it with `level.Error` after TLS
setup succeeds, so a later startup failure does not report an endpoint that never served.

### Access model beyond the first patch

| Option | Fit and cost |
| --- | --- |
| Loopback HTTPS with an authenticated host proxy or local scraper | Bounded development configuration and a production candidate only with an owned access path. A proxy/scraper is additional software with build, support, upgrade and credential ownership; none is currently supplied by this change |
| Native mTLS | Good candidate if direct remote appliance scraping is required: add a client CA and `RequireAndVerifyClientCert`, issuance/rotation, an explicit revocation policy and wrong/missing/untrusted-certificate tests. Current TLS flags configure the server certificate only; they do not authenticate the scraper |
| Exporter-toolkit web configuration | Standard exporter approach worth discussing if basic auth/mTLS/config reload are needed broadly; introduces another configuration/dependency surface and overlaps existing TLS options, so avoid in the initial patch |
| External kubeconfig with delegated Kubernetes auth | Can support an out-of-cluster exporter but still requires a cluster, credentials, network availability and Kubernetes review API permissions; does not meet standalone operation |
| Automatic unauthenticated fallback or restoring the old HTTP exporter | Reject for this change: changes security based on credential failure or replaces the intended target with a different release contract |

TLS trust must match the scraper's actual DNS/IP endpoint. Self-signed startup is
a convenience for a lab, not certificate issuance or durable trust. The local
prototype used `curl -k` only to isolate authentication behavior; that is not a
production scrape configuration.

The [exporter-toolkit web configuration at `da538ec9`](https://github.com/prometheus/exporter-toolkit/blob/da538ec96a1e990f7891389c5264f81f0f69e9c8/docs/web-configuration.md)
supports client-certificate and basic-auth configuration with request-time
reloads; its documentation labels the format experimental. That is an option
to evaluate, not an established frr-k8s interface. The proposed bounded labels,
optional expensive collectors and explicit collection-error reporting follow
the [Prometheus exporter guidance](https://prometheus.io/docs/instrumenting/writing_exporters/).

### Adjacent findings to handle separately

Source inspection and the standalone prototype exposed these existing behaviors at
upstream `0d3197b`. The WIP at `f62448f` already addresses the certificate-pair
check, the signal/shutdown lifecycle and the certificate-watcher error; the
unbracketed-IPv6 listener and the missing server tests for supplied-certificate
reload remain. They need focused patches/tests where relevant, not a broad
first-patch rewrite:

- `tlsconfig.For` checks for **both** cert and key; providing only one silently
  selects a self-signed certificate. Reject an incomplete pair before serving.
- Listener construction uses `fmt.Sprintf("%s:%d", address, port)`. An unbracketed
  IPv6 literal such as `::1` fails. Use `net.JoinHostPort` and test IPv4, IPv6 and
  hostname cases before offering an IPv6 example. The default `0.0.0.0` bind is
  dual-stack on Linux with `net.ipv6.bindv6only=0` (checked 2026-10-27: `*:` listener,
  `[::1]` scrape returned 200), so a firewall must cover both families.
- `vtysh.Run` uses `CombinedOutput`, so anything `vtysh` writes to stderr breaks JSON
  parsing. On FRR 10.6.2 without `/etc/frr/vtysh.conf`, `vtysh` prints a warning and the
  scrape returned HTTP 200 with no `frrk8s_*` series (checked 2026-10-27). The EGA roles
  deploy `/etc/frr/vtysh.conf` on the host; a separate exporter container must see it too.
  `vtysh` exits 0 in that case, with valid JSON on stdout and the warning on stderr.
  The same `Run` serves `/livez` and the status exporter. In-cluster deployments are
  unaffected today because the Helm chart and CNO ship `vtysh.conf` into the shared
  `/etc/frr`, but a failure is logged only as `exit status 1`. A prototype using
  `Output()` and adding stderr to the error on failure passed tests that fail on the
  current code, and the collector then parsed the real 10.6.2 output;
  `frr_exporter` already separates stderr this way.
- The main metrics package has no tests at the checked revision. TLS tests cover
  option parsing; actual supplied-certificate, hot-reload and client-trust behavior
  need targeted server tests if touched.
- Supplied-certificate mode intercepts SIGTERM/SIGINT for the certificate watcher
  but does not stop the HTTPS listener. A process-level probe with a trusted
  certificate remained running after SIGTERM; the self-signed control exited.
  Treat this as a required lifecycle fix before appliance qualification, not
  evidence that retaining the image's init process alone makes stop work.
  In-cluster deployments mask it: the Helm chart and CNO both set
  `terminationGracePeriodSeconds: 0`. Under systemd it waits for the stop timeout.
  A prototype passing the caller's context to `tlsconfig.For` and using
  `ctrl.SetupSignalHandler()` with a bounded `srv.Shutdown`, the idiom of the other
  frr-k8s binaries, stopped in about 0.6 s with exit 0 in both certificate modes,
  against 15.6 s and SIGKILL before (checked 2026-10-27). It does not yet handle the
  certificate watcher's returned error.

The metrics `main` should own one process context and its signal registration,
pass that context to certificate watching, and explicitly stop the server with a
fresh bounded shutdown context when termination arrives. `tlsconfig.For` is only
called by this exporter in the inspected source, so adding a caller-owned
context need not change the controller's TLS option parser or introduce a
general service framework. Stop new requests, cancel and bound active CLI work,
and wait for HTTP shutdown/forced-close and child cleanup before returning from
`main`. `ListenAndServeTLS` returns as soon as shutdown closes the listener;
that return does not mean active requests finished. Close remaining connections
on deadline and complete cleanup within the container/systemd grace period.
Test SIGTERM and SIGINT with both certificate modes, while idle and during a
blocked CLI query; assert cleanup completion, not only process exit. A forced
SIGKILL is a failed graceful-stop check.

Observe the certificate watcher's returned error too. The current goroutine
discards it, but [controller-runtime 0.25.1's `Start`](https://github.com/kubernetes-sigs/controller-runtime/blob/67b72c2517be1d2b0dec612477eb20c3c959a8aa/pkg/certwatcher/certwatcher.go)
can fail initial watch registration before starting either watch or periodic
reload, without logging that failure. Log non-cancellation failure and terminate
serving through the same bounded shutdown path, exiting nonzero for supervisor
restart. `Start` already retries registration for ten seconds; no additional
retry subsystem is needed. Test registration failure separately from a temporary
reload error, where retaining the last valid certificate is expected.

Mount an appropriate certificate directory read-only when rotation uses atomic
file replacement. An individually bind-mounted file retains the old inode after
the host renames a replacement into its path; a directory mount sees the new
file. Exercise a real TLS handshake before/after rotation with fresh client
connections and CA/name
validation, including a temporarily mismatched pair. The watcher retaining its
last valid certificate on read errors needs observable errors and expiry
handling, not an assumption that every file change was applied.

## Collection semantics and failure behavior

### Existing series

The BGP collector emits session state, advertised/received prefix occupancy and
message counters by `peer,vrf`. Prefix series ending in `_total` are actually
gauges: retain that existing contract, use their raw values, and do not apply
`rate()` to them. UPDATE counters measure messages, not the number of routes
announced/withdrawn. Do not rename existing series or add a label to them in a
compatible feature patch.

`ParseNeighbours` currently sums `addressFamilyInfo` across families. A synthetic
IPv4-plus-EVPN peer with 2+5 advertised and 3+7 received prefixes emits 7 and 10.
To expose EVPN separately, retain that aggregate and add gauges such as
`frrk8s_bgp_announced_prefixes` and `frrk8s_bgp_received_prefixes` labeled
`peer,vrf,afi,safi`. Those names and normalized label values are proposals. FRR
10.4.3 produces the JSON key `l2VpnEvpn`; map known families explicitly, do not
silently treat a missing family as zero, and test mixed-family and EVPN-only
neighbors. One TCP BGP session has shared message counters, so do not copy those
counters onto each AFI/SAFI and imply independent route activity.

FRR legitimately omits `sentPrefixCounter` when the family has no update
subgroup, including the probe's configured but down peer. Model that field as
optional: omit only its new advertised-prefix gauge, retain valid received
counts and peer-down state, and keep collection successful. Preserve existing
aggregate behavior. Schema validation must distinguish this supported absence
from malformed data; a missing measurement is not an observed zero.

BFD emits state, control/echo packet counters, session up/down events and zebra
notifications, also by `peer,vrf`. Current identity does not include local
address/interface or single-hop versus multihop mode. The audit configured three
valid sessions to one peer in one VRF: one established single-hop session and
two down multihop sessions with different local addresses. The exporter emitted
duplicate label sets, the registry rejected them, and `ContinueOnError` served
HTTP 200 with a surviving down-state sample. This can misreport an established
session; it is not merely a hypothetical cardinality issue.

FRR's session key is the address family, multihop flag, peer, local address,
interface, VRF name and BFD name
([`struct bfd_key`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/bfdd/bfd.h)),
so `(peer, vrf)` is a strict subset of it. Both the peers and the counters JSON use the
same header, which carries `peer`, `local`, `vrf`, `interface` and `multihop`, and
both carry the session `id`
([`_peer_json_header`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/bfdd/bfdd_vty.c)).
The exporter's counters struct keeps only `peer`, which discards that identity. The
header omits `vrf` when the session's VRF name is empty, whereas the upstream
fixtures show `"vrf":"default"`; the parser must handle both and the chosen image's
real output must settle which one it emits. Source reading did not establish
whether `local` is omitted for a zero address in every mode; recheck it against real
output.

Define identity and compatibility before changing BFD query scope. Retain local
address, interface and mode in parsing, and use the daemon session ID only to
correlate observations across reads, not as an ever-changing metric label. Join
the peers read to the counters read on that ID with the full key as a cross-check,
never on peer address alone; fail the collector on a duplicate full key or a
counters entry with no matching peer.
Propose additive session families with stable endpoint labels; do not silently
change the labels of existing `peer,vrf` families. Existing families can retain
their meaning for uniquely identified groups. For ambiguous groups, agree an
explicit aggregate contract or reject the unsupported ambiguity through
collector failure; never select whichever sample happens to be gathered first.
Test that every emitted family has unique label sets and that success is false
when the selected contract cannot represent the data. BFD can be absent by
design; only enable its failure alerts where sessions are expected.
Its VRF discovery also comes from BGP, so qualify BFD-only VRFs before claiming
it observes every configured BFD session in a standalone FRR instance. A real
10.4.3 probe confirmed this gap: a configured BFD session in a kernel VRF without
a BGP instance was returned by the BFD CLI but its VRF was absent from both BGP
discovery commands. The collector therefore never queries it. A VRF with an L3
VNI appeared in BGP discovery, which must not be generalized to BFD-only VRFs.

Prefer evaluating the bulk `show bfd peers json` and
`show bfd peers counters json` commands, grouping their results by the explicit
VRF field. Both returned the BFD-only VRF in the real probe. The
[`bfdd_vty.c` producer](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/bfdd/bfdd_vty.c)
filters only when a VRF is supplied. This can remove BFD's dependence on BGP
discovery and reduce its command count to two. Extend the counters parser to
retain VRF/session identity, handle default-VRF representation explicitly and
test missing/recreated sessions between the two reads; do not merge counters
from different VRFs merely because their peer IPs match. Qualify older supported
FRR versions before changing the default query strategy.

### Failure visibility and deadlines

[Collectors](https://github.com/metallb/frr-k8s/tree/0d3197bbe0090b88b4a106c222cc8c5118168138/cmd/metrics/collector)
log vtysh/parse errors and return without error metrics. `promhttp.ContinueOnError`
cannot identify an error that the collector only logged. `/metrics` can still
return HTTP 200 with Go/process metrics and no BGP/BFD series. BFD can emit state
before its later counters query fails, so a scrape can also contain partial data.
These are observed behaviors, not only theoretical risks.

The existing handler does expose `promhttp_metric_handler_errors_total` through
its registered handler options. It catches gathering/encoding errors, including
duplicate metric sets; it does not catch a vtysh error merely logged by a
collector. Its increment happens after gathering, so the failing response can
still contain the previous counter value. This source behavior is explicit in
[`client_golang` v1.24.0, `48dd383f`](https://github.com/prometheus/client_golang/blob/48dd383f94cc36bb0179724166383effd9f64847/prometheus/promhttp/http.go).
Use that existing diagnostic alongside per-collector status rather than
describing all error visibility as absent.

Recommend a small common collection status contract, for example
`frrk8s_collector_success{collector="bgp|bfd|evpn"}` and
`frrk8s_collector_duration_seconds{collector=...}`. Exact names require review.
Use a const `collector` label in each collector's status/duration descriptors:
[separate collectors cannot register identical descriptors](https://github.com/prometheus/client_golang/blob/48dd383f94cc36bb0179724166383effd9f64847/prometheus/registry.go).
Test registration and gathering with BGP, BFD and enabled EVPN together.
Emit status for every enabled collector, distinguish an empty successful result
from a failed read, and omit affected data on failure. Success means all required
reads, schema/presence checks and metric-identity checks passed, not just that
the CLI exited zero. Prefer constructing a complete bounded collector result
before emitting it: a failed BFD counters read must not leave the same collector
advertising success with only its state half. Separate independent collectors
can still produce useful data when another fails. Preserve the handler's partial
response policy and add explicit collector failure signals. Alert on exporter
`up` and required collector status presence and validity.

`vtysh.Run` uses `exec.Command(...).CombinedOutput()` without a context/deadline.
The HTTP server's three-second `ReadTimeout` bounds request reads, not FRR
collection. Use promhttp's existing `MaxRequestsInFlight` to bound admitted
scrapes, returning 503 on excess rather than adding a queue/cache. Its HTTP
`Timeout` does not cancel gathering. Since `Collector.Collect` receives no HTTP
request context, derive one total collection budget from the exporter lifecycle
context and share it across discovery and CLI reads; per-command limits must fit
within that budget. Preserve a default wrapper for the status controller or
update/test both callers.

Use `CommandContext`, bounded output and explicit timeout errors, but also bound
process/pipe waiting: cancellation kills only the direct process, and default
`Wait` can outlive the deadline while a descendant holds an output pipe. A finite
`Cmd.WaitDelay` bounds that wait; it does not terminate descendants. Test cleanup
for any supported CLI path that spawns children. Apply execution/concurrency
bounds to `/livez`'s `show daemons` too: it uses the same CLI outside the metrics
handler's admission limit and authentication. Preserve its response meanings.

VRF discovery currently runs `show bgp vrf all json`, dumping routes just to get
VRF names. BGP does this once and BFD repeats it for peers and counters: at least
three full VRF/table discovery commands per scrape before their per-VRF queries.
[Upstream #507](https://github.com/metallb/frr-k8s/pull/507) changes discovery to
`show bgp vrfs json` and updates fixtures. Reuse that change if merged rather
than duplicating it. Its new JSON shape must match the parser; swapping only the
command is wrong. Evaluate a shared per-scrape VRF list after that improvement;
avoid a background polling/cache subsystem unless measurements justify one.

### Liveness has a narrower meaning

`/livez` calls `show daemons` and expects zebra, bgpd, watchfrr, staticd and bfdd.
A command failure gives 500 and a missing expected daemon gives 404. Success
proves neither BGP peering nor EVPN forwarding. Preserve existing Kubernetes
probe behavior; do not replace it with an always-successful process probe.

Do not infer that the appliance's two-line `bgpd=yes`/`bfdd=yes` file necessarily
prevents zebra/staticd startup: FRRouting 10.4.3's
[`daemon_list`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/tools/frrcommon.sh.in)
forces zebra/staticd/mgmtd on when available. Inspect the selected packaged script
and actual daemon list. If supported appliances intentionally omit BFD/staticd,
separate process liveness from an explicitly configured daemon-readiness policy;
test the actual lifecycle rather than weakening cluster probes speculatively.

## EVPN data sources and proposed metric contract

### What FRR 10.4.3 actually exposes

The evidence is the JSON-producing C code, not guessed command output. Retain
synthetic fixtures modeled on it and obtain reviewed output from the exact RHEL
payload before finalizing parsers. Upstream topotest expected JSON can be a
partial match, so a fixture alone is not a complete schema.

| Command | Verified shape / meaning | Consequence for the collector |
| --- | --- | --- |
| `show evpn json` | Global object with `numVnis`, `numL2Vnis`, `numL3Vnis`, duplicate-detection configuration and multihoming details; disabled EVPN can return `{}` | Useful capability/context observation; do not interpret `{}` as an enabled appliance with every metric zero |
| `show evpn vni json` | Object keyed by VNI; L2 entries contain `vni`, `type`, `vxlanIf`, `tenantVrf`, `numMacs`, `numArpNd`, numeric `numRemoteVteps`, optional `remoteVteps` array of IP strings | Best first bulk source for VNI inventory and counts; a known zero-MAC VNI still has an entry |
| Same command, L3 entry | `numMacs` counts router MACs, `numArpNd` counts next hops, and `numRemoteVteps` is the string `"n/a"` | Distinguish VNI type and semantics; omit unsupported remote-VTEP measurement rather than invent zero or port the legacy `-1` sentinel |
| `show evpn vni <vni> json` / `show evpn vni detail json` | Single object / array of detailed objects. L2 uses `vxlanInterface`, and `remoteVteps` entries are objects with `ip,flood`; L3 detail has a state | Do not reuse the summary struct blindly or invent a common L2 `state` field. Prefer the summary before adding per-VNI detail queries |
| `show bgp l2vpn evpn vni json` | Top-level global metadata alongside VNI-keyed objects with string-valued `inKernel` (`"True"`/`"False"`), type, RD/RTs and originator fields | Do not decode every top-level key as a VNI. Describes control-plane knowledge and kernel presence, not end-to-end VNI health; it can be empty on a pure relay |
| `show evpn mac vni all json` | VNI-keyed MAC maps, omitting zero-MAC VNIs; entries have `type` of `local`, `remote` or `auto`, sequences, duplicate flags and forwarding metadata | Useful for optional local/remote/duplicate aggregates, expensive at scale. Do not publish MAC/IP/sequence as time-series labels |
| `show evpn es detail json` | Array of segment objects with `esi`, optional `accessPort`, `flags`, `dfPreference`, counts and remote VTEP details | Candidate local ES/DF metrics; require `local` applicability and explicit operational flags. A remote-only segment without `nonDF` is not evidence that this appliance is DF |

Primary producer evidence:
[`zebra_evpn.c`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/zebra/zebra_evpn.c),
[`zebra_vxlan.c`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/zebra/zebra_vxlan.c),
[`zebra_evpn_mac.c`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/zebra/zebra_evpn_mac.c),
[`zebra_evpn_mh.c`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/zebra/zebra_evpn_mh.c)
and [`zebra_vty.c`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/zebra/zebra_vty.c).
BGP family keys and kernel-presence fields come from
[`bgp_vty.c`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/bgpd/bgp_vty.c) and
[`bgp_evpn_vty.c`](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/bgpd/bgp_evpn_vty.c).

The summary avoids serializing every MAC, but it is not constant cost:
`num_valid_macs` walks the MAC table, excluding internal auto-only entries.
Full MAC commands traverse and serialize much more data; FRR itself calls the
detail operations expensive at scale. Benchmark expected VNI/MAC cardinalities,
JSON size and daemon CPU before choosing collection intervals. If a local/remote
split becomes required at high scale, a FRRouting summary enhancement may be
preferable to dumping every MAC. That would require a separate C/RHEL-package
delivery path, not only an openshift/frr Go patch.

### Proposed additive metrics

All names here are proposals for review, not shipped series. Keep the established
`frrk8s` namespace, use gauges for occupancy/state, fixed label vocabularies and
additive compatibility. Start an EVPN collector disabled by default so ordinary
BGP-only deployments do not query unsupported/unused EVPN commands. Enable it
explicitly for the required appliance role after capability qualification.

| Proposed series | Labels / type | Meaning and limits |
| --- | --- | --- |
| `frrk8s_evpn_vni_info` | `vni,vrf,type,interface`; gauge 1 | Observed inventory, not expected inventory or health. Keep descriptive interface labels on info rather than every measurement |
| `frrk8s_evpn_macs` | `vni,vrf`; gauge, L2 only | L2 valid MAC occupancy; omit for L3 VNIs rather than mixing router MACs into the same measurement |
| `frrk8s_evpn_neighbors` | `vni,vrf`; gauge, L2 only | L2 ARP/ND occupancy; L3 next hops require their own future family |
| `frrk8s_evpn_remote_vteps` | `vni,vrf`; gauge | L2 known remote-VTEP count, not reachability. Omit when not applicable |
| `frrk8s_evpn_remote_vtep_present` | `vni,vrf,vtep`; gauge 1, optional | Membership for expected-specific-VTEP checks; bounded by configured VNI/peer scale and emitted only if that requirement needs it |
| `frrk8s_evpn_es_df` | `esi`; gauge 0/1 for applicable local ES | Local DF role; do not infer per-VNI role from an ES-wide flag or report every non-DF as failed |
| `frrk8s_evpn_es_oper_up` | `esi`; gauge 0/1 | Local segment operational state from verified flags; absence, remote-only ES and bypass require explicit handling |
| Collector status/duration | fixed `collector`; gauges | Completeness and cost of the enabled collector; alerts need these alongside exporter `up` |

Start with L2-only occupancy families and a VNI info family that can identify
both types. Skip only the explicitly unsupported L3 measurements, while keeping
mixed L2/L3 parsing and collector status valid; do not fail an entire appliance
because an L3 VNI is present. Add the address-family prefix
gauges independently of zebra's EVPN collector because a route relay needs them
without owning local VNIs.

Use optional/pointer fields or explicit presence checks for required numbers and
booleans. Tolerate additive unknown JSON fields but reject malformed required
fields, mismatched VNI keys, invalid ranges and unexpected measurement types.
Do not let Go zero values turn an absent field into healthy state. Test `{}`, `[]`,
missing optional arrays, mixed L2/L3, unknown commands, warning text with an exit
status of zero, truncated JSON, one failed subquery and a disappearing VNI.

### Learning, reachability and DF need honest semantics

Plotting MAC occupancy over time provides a useful learning view. `rate()` on an
occupancy gauge is not a learning-event rate, and differences between sampled
tables miss intermediate moves. Per-MAC sequence values and duplicate-detection
counts are not a ready-made global monotonic MAC-mobility counter. True learn,
withdraw or move rates need a defined source event/counter and reset behavior.
Keep individual MAC diagnostics in on-demand FRR commands, not Prometheus labels.

A known remote VTEP or an established BGP session does not prove its VXLAN data
path works. BGP next hops can differ from BGP peers, especially through a relay.
Define VTEP alerts using the requirement's intended signal: missing expected
control-plane membership, a mapped BFD session, an interface failure, or an
explicit data-plane probe. Name each accordingly. Choose a supported measurement
source for latency rather than making it a side effect of the exporter patch.

FRR 10.4.3's BFD JSON has `rtt-min`, `rtt-avg` and `rtt-max` in microseconds,
but these are BFD echo samples, not generic control-session or application
latency. With no valid samples it reports zeros, including in the audit's up
session with echo disabled; the exporter currently discards these fields. The
[`bfd_packet.c` sampling path](https://github.com/FRRouting/frr/blob/6ddbeb5eaf71bc5a3f05f22e211684fb85a34091/bfdd/bfd_packet.c)
and `bfdd_vty.c` must be checked before proposing RTT gauges. In this source
`_display_rtt` initializes the minimum to 1000 microseconds, which can understate
the minimum when every stored sample is larger; recheck the selected RHEL
package's patched source. Adding those JSON fields alone would neither establish
measurement validity nor satisfy the full latency criterion. Do not represent
missing echo measurements as healthy zero latency.

DF role changes are legitimate failover. Alert only against the intended local
ES/HA policy with convergence time, coverage checks and all expected active
participants. Summing DF gauges from currently visible nodes cannot prove a
single DF when a participant is unobserved. Account for bypass, startup delay and
administratively down segments before defining a zero/multiple-DF alert.

### Legacy migration contract

The v1.12.0 L2VPN collector runs BGP EVPN summary plus `show evpn vni json`. It
provides aggregate MAC, ARP/ND and remote-VTEP gauges with labels
`vni,type,vxlanIf,tenantVrf`. Its remote-VTEP gauge uses `-1` for nonnumeric output.
It does **not** provide DF metrics, per-MAC mobility events or VTEP reachability.
Its [common collector](https://github.com/tynany/frr_exporter/blob/85392e48b7b85c243298f23faf0a92821a7f7a28/collector/collector.go)
also exposes collector success/duration, and its
[CLI wrapper](https://github.com/tynany/frr_exporter/blob/85392e48b7b85c243298f23faf0a92821a7f7a28/collector/command.go)
has execution timeouts. Preserve that operational visibility when replacing it.

Migration tests should compare intended meanings, not force the legacy names,
sentinel values or mislabeled `_total` gauges into new series. Inventory existing
dashboards/rules before removing the old exporter. No Grafana dashboard or alert
source was found in the merged EGA collection at the inspected revision.

## Runtime, image and collection integration

### Preferred appliance candidate

For the merged embedded-FRR image, prefer running the exporter in
a separately managed container **from the same pinned FRR image**, with its
command set to `/frr-metrics` while retaining the image's tini entrypoint. That
preserves its own vtysh, RHEL users,
glibc and binary provenance while separating its lifecycle from routing. This is
a proposed runtime choice under decision 10, not an approved unit definition.
CORENET-7505 prohibits an extra health-check container; this proposal adds no
health-check container and needs review as the metrics runtime choice.

The metrics process does not need FRR's broad routing capabilities. Test it with
no capabilities, a read-only root filesystem, an appropriate non-root image
user/group, only the needed config/socket mounts, and an explicit bind address.
Collection through Unix sockets does not require the router's network namespace.
Choose the container listener and host publication together:

| Network layout | Container listener | Host access |
| --- | --- | --- |
| Private namespace with a published port | Bind a container-reachable interface, for example `0.0.0.0:9141`; expose no other publication | Publish explicitly to host loopback, for example `127.0.0.1:9141:9141`, for the selected local consumer |
| Private namespace, consumer sharing that namespace | Container loopback can work | Host loopback is a different interface; an external host consumer needs an explicit path |
| Host namespace | Bind host loopback explicitly for a local-only endpoint | No container port publication; qualify any approved remote address separately |

`--network=none` is useful for an internal socket/CLI probe; it does not supply a
host scrape path. Validate host reachability and the absence of unintended remote
reachability on the target runtime.

Derive socket UID/GID and directory permissions from
the selected package/image and runtime, rather than retaining world-writable
directories as the access mechanism.
Certificate paths/reload and `/run/frr` access must work under SELinux enforcing.
A read-only socket-directory mount does not make the FRR command API read-only:
the process can still connect to the VTY socket. Restrict process identity and
mounts accordingly. Shared sockets need a shared labeling design; mounting the
same source into two containers with independent private `:Z` relabels can break
the other consumer. Do not solve this by copying `--privileged` or disabling
SELinux labels without qualification.

| Alternative | Assessment |
| --- | --- |
| Host-extracted exporter | Needs compatible dynamic libraries, host `/usr/bin/vtysh`, socket/config permissions and matching architecture. Current embedded design installs no host FRR RPM, so copying only `/frr-metrics` is incomplete |
| `podman exec frr /frr-metrics` | Useful for a bounded experiment, but a client process and a container-replacement lifecycle are harder to supervise independently. Prove signals, orphan cleanup, exporter restart and FRR recreation before selecting it |
| Wrapper that backgrounds the exporter with FRR | Couples routing and metrics supervision/termination. Avoid replacing the image entrypoint with an ad hoc multi-process shell merely to launch metrics |
| Host FRR package plus host exporter | Can be coherent but changes the embedded-container direction and requires the payload decision, library/FIPS checks and paired-role lifecycle validation |

### Interim exporter from the embedded 4.22 image

The FRR image the appliance already pins (`openshift4/frr-rhel9@sha256:82fd7cc0…`,
`v4.22.0-202609221726.p2.g1277b23`, a manifest list for amd64, arm64, s390x and
ppc64le) contains a `/frr-metrics` that needs no cluster. Its flags are
`--metrics-bind-address` (default `127.0.0.1`), `--metrics-port` (default `7573`),
`--metrics-path` and an unused `--kubeconfig`; it serves plain HTTP with no TLS or
auth. Its collector, vtysh and liveness sources are byte-identical to upstream main
`58664da`, so the series names and `peer`/`vrf` labels match the 5.x exporter; only
`exporter.go` (listener, TLS, auth) differs. The image ships RHEL 9.8,
`frr10-10.4.3-3.el9_8.2`, `/usr/bin/vtysh`, user `frr` (998:997, also in `frrvty`) and
an empty `/etc/frr/vtysh.conf`; the exporter is built with Go 1.25.14 and
`strictfipsruntime`.

Checked 2026-10-27 in rootless containers: two routers from that image with eBGP,
BFD and L2VPN EVPN, plus one unreachable peer; the exporter in a separate container
from the same image, `--user frr`, `--cap-drop all`, `no-new-privileges`,
`--read-only`, sharing only the router's `/var/run/frr`, with effective, permitted and
bounding capabilities all zero.

| Case | `/metrics` | `/livez` |
| --- | --- | --- |
| Routers up | 200, 21 `frrk8s_*` families per peer, up 1 for the live peer and 0 for the dead one; prefix gauges summed across families | 200 |
| Router stopped, socket files left | 200, no `frrk8s_*` series, log `exit status 1` | 500 |
| Router restarted | Series recover | 200 |
| No `/etc/frr/vtysh.conf` | 200, **no `frrk8s_*` series** (`invalid character '%'`) | **200** |
| `podman stop` | Exits in about 0.3 s (no graceful-shutdown handler) | |

This makes BGP/BFD collection, dashboard development and an e2e scrape possible now,
without waiting for slice 1 upstream. It is an interim, not the target: the
listener is plain HTTP, so it is acceptable only on host loopback; the collector
defects above (summed families, BFD identity, silent collection failure) apply
unchanged; and every later published build (4.23, 5.0 to 5.2) requires in-cluster
config. `registry.redhat.io/openshift4/frr-rhel9` has tags up to v4.22; a newer 4.22
build, `v4.22.0-202610241138.p2.g943578e`, changes only Go/protobuf, and every 4.22
build is tagged `v4.22.0`, so pin by digest. Using it needs decision 10's owner to
accept it as the interim payload, and an answer to whether running this OpenShift
payload component outside OpenShift on a RHEL 10 bootc host is supportable (z-stream
CVE updates against a pinned digest, FIPS with a RHEL 9 userspace on a RHEL 10 host).
Not yet checked: SELinux enforcing, the real `frr-container.service` layout,
bootc systemd lifecycle and FIPS mode.

### Concrete EGA integration work

At EGA main `43e3188`, `frr-container.service` loads an embedded container and the
image does not install or enable `frr-metrics.service`. That unused file still
expects `/usr/bin/frr-metrics` and orders after `frr.service`, a different unit.
The existing runtime-smoke work is separate and must be rebased/rechecked before
changing it; a binary hash in smoke evidence is not an exporter scrape.
The emulated e2e lane (`test/e2e`, merged in #22 for CORENET-7508) sets
`frr_exporter: false` and defers metrics validation to this story. It is the natural
place to add exporter, restart-recovery and scrape checks once a runnable exporter
exists; today it validates none of them.

Agree one image/collection service contract: unit/container names, which side
owns defaults/configuration, command flags, port/path, restart dependencies,
user/group, socket and certificate locations, logs and externally scraped labels.
`After=` orders service startup; it does not mean FRR is ready or cause restarts
when a dependency is recreated. Test start-before-config, FRR late readiness,
FRR crash/replacement, exporter crash, role-notified restart, reboot, upgrade,
rollback and scrape recovery. Put image-owned units in the selected image's
vendor-unit location and Ansible-owned overrides/configuration in its local
locations, as the [Containerfile contract](containerfile-refactor-spec.md) describes.

The merged router unit owns `RuntimeDirectory=frr`. Stopping it can remove that
directory; an exporter already bind-mounted to the old directory will not follow
a newly created directory at the same host path. Choose either a stable, correctly
owned runtime socket directory across service restarts or a dependency/recreation
path that remounts
the exporter after directory replacement. Include that replacement in restart
tests; restarting only the FRR process against a retained directory misses it.

Migrate `ansible/roles/evpn_monitoring/{tasks,defaults,meta}` and its README
together, plus inventory examples, `ansible/README.md` and teardown. Include the
FRR task/handler pairs in `evpn_onprem_appliance`, `evpn_cloud_workload` and
`evpn_cloud_infra`. As of #22 each handler restarts `frr-container.service` when
`service_facts` lists it and otherwise falls back to Podman with `frr_image`.
Template notifications are flushed before monitoring deployment. Nothing restarts
the exporter when the router unit restarts (the router unit owns `RuntimeDirectory`,
below), and the Podman fallback still does not preserve the same-image
router/exporter contract. Make config-triggered restart cover the exporter and the
selected payload; startup and a successful first scrape alone miss this mismatch. The monitoring role looks for `frr-exporter.service` and otherwise runs
the legacy container; renaming only the image unit starts another exporter.
Support a deliberate variable migration for `monitoring.frr_exporter` and its
image input, reject unsupported modes before mutating the host, and verify
deployment from the built/installed collection. Retire the legacy container/unit
without stopping the selected new runtime. Preserve idempotence.
Cover both FRR and node exporters on enabled-to-disabled transitions: stop/disable
their managed units and remove their containers as appropriate; merely skipping
tasks leaves them running. At `43e3188`, `ansible/playbooks/deploy.yml` applies
monitoring to all three host groups, while `teardown.yml` removes exporter containers
only on-prem. Open PR [#23](https://github.com/openshift/evpn-gateway-appliance/pull/23)
(CORENET-7515, not merged) would move the `cloud_workload` play, including
`evpn_monitoring`, from `deploy.yml` to a new `deploy-dev.yml` and leave `teardown.yml`
unchanged; recheck the production group list after it lands.
Cleanup must cover every deployed group and stop the owning service
before removing its container/configuration, otherwise `Restart=always` can
recreate it. Test teardown and redeploy per group, limiting cleanup to resources
owned by this deployment.

Use the approved rebuilt image digest in the native consumer. The merged Containerfile pins
4.22 content; a flag present in source or a developer overlay is not proof the
pinned image contains it. Verify `/frr-metrics --help`, actual startup and required
series from every target-platform binary. Keep build provenance/SBOM and runtime
evidence. Recheck Red Hat Go/FIPS behavior on the actual candidate rather than
copying the upstream statically built development binary into a release image.

### Proposed units, ownership and e2e checks

A source-level design, not yet run on an appliance. Add an image-owned unit in the
vendor unit directory that runs `/frr-metrics` from the same `frr:embedded` image:
`--network host`, `--user frr:frrvty`, `--cap-drop=all`, `no-new-privileges`,
`--read-only`, `/var/run/frr` mounted read-only, and explicit
`--metrics-bind-address=127.0.0.1 --metrics-port=7573` so the 4.22 and 5.x binaries
present the same endpoint (5.x also needs the slice 1 flag and its TLS settings).
Tie it to the router with `BindsTo=`, `PartOf=` and `WantedBy=frr-container.service`,
replacing the unused `frr-metrics.service`. Keep the image's own empty
`vtysh.conf` rather than mounting `/etc/frr`, and test that the exporter never runs
without one, given the silent empty scrape above.

Two router-unit changes are prerequisites. `frr-container.service` mounts
`/var/run/frr` with a private `:Z` relabel, which gives the directory a new private
category on every start and locks out a confined second container; use a shared
`:z` label instead, not `label=disable` on the exporter. It also owns
`RuntimeDirectory=frr` with mode 0777, so a restart replaces the directory under an
exporter mount; add `RuntimeDirectoryPreserve=restart` or move the directory to an
image-owned `tmpfiles.d` entry, and drop the world-writable mode
([source audit](source-audit.md#1-security--identity-findings)). Prove on the real
unit that FRR's own `Restart=always` propagates through `BindsTo`, and that a local
`systemctl disable` survives the bootc `/etc` merge.

For the collection, replace `monitoring.frr_exporter` with a `monitoring.frr_metrics`
switch that requires `frr-metrics.service` in `service_facts` and has no Podman
fallback (the e2e inventory's `frr_image` is community `quay.io/frrouting/frr:10.5.3`,
which has no `/frr-metrics`). Fail with a migration message if the old variable is
set, stop and disable units when disabled, and remove any leftover legacy container
idempotently. The FRR handlers already restart `frr-container.service`, and
`PartOf=` carries that restart to the exporter.

[delivery-plan.md](delivery-plan.md) assigns the exporter swap and idempotent teardown
to CORENET-7499, which is unassigned, and dashboards and alerts to 7504, while
`test/e2e/README.md` defers metrics validation to 7504. Agree that split with the
team before changing the role. A proposed order: (1) image unit, router-unit fixes
and a 7573 scrape in `image/tools/smoke-nested.py`; (2) the role migration with
teardown for every group, after #23 lands; (3) e2e checks; (4) the 5.x payload
switch once slice 1 and its downstream build exist. The parked CORENET-7678 runtime
branch copies these image files and must be rebased before either lands.

In the e2e lane, the open job [openshift/release#87688](https://github.com/openshift/release/pull/87688)
bakes `ocp/4.22:metallb-frr` into the appliance as `FRR_IMAGE`; confirm it is the same
build as the pinned `frr-rhel9` with `/frr-metrics -h`. Enable the switch in
`test/e2e/inventory/group_vars/all.yml` and add a task to `evpn_health_check` that
polls `http://127.0.0.1:7573/metrics` until each expected peer's
`frrk8s_bgp_session_up` is 1 and the `frrk8s_*` set is not empty. Add restart and
exporter-kill recovery checks to the harness rather than the shipped health check.
The nested lane does not prove SELinux enforcing; that needs the real AMI.

### Scraping, expectations, dashboards and rules

Choose where Prometheus lives and how it discovers/reaches each appliance before
authoring a deployable scrape configuration. A cluster ServiceMonitor for frr-k8s
does not automatically discover external appliances. Agree an external-target
mechanism, network path, CA/server-name/client credentials, rotation and job
labels; keep credentials outside dashboard/rule source. Do not grant the
appliance Kubernetes API access solely to scrape it.

Use a stable configured appliance identity and role across FRR, node and transport
sources. Exporter `instance` values often differ by port, so joins on `instance`
alone will not join a node-exporter target with an FRR target. Retain job/instance
for provenance while defining explicit join keys and duplicate-target behavior.
The infrastructure relay is not expected to have VXLAN interfaces/local VNIs;
the [production topology](networking-spec.md) and enabled role determine which
panels/alerts apply.

Observed inventory cannot detect something that vanished before the scrape.
Derive a small declared expectation set from validated deployment configuration
for enabled collectors, peers, VNIs, segments and transport resources. A node-exporter
textfile or equivalent versioned scrape configuration is a candidate, not a new
generic inventory framework. Define its update/removal ownership and freshness.
Compare expected and observed identities explicitly; a global `absent()` test
does not enumerate per-peer or per-VNI omissions. Keep exporter-down,
collector-failed, expected-object-missing and object-observed-down distinct.
Treat required collector status missing while `up == 1` as unavailable:
[comparisons against zero do not detect absent series](https://prometheus.io/docs/prometheus/latest/querying/operators/#comparison-binary-operators).
Include successful HTTP scraping with required status omitted in rule fixtures.

Plan dashboards in layers: appliance/service/interface state; BGP/AFI/SAFI and
BFD; VNI/MAC/segment observations; DX/VPN and explicit probes. Show unavailable
or unsupported data as such, not healthy zero. Define alert thresholds and
convergence timers with the owner; test healthy, failure, missing series,
partial collection, counter reset, maintenance/intentional removal, failover
and recovery. Use the existing
[native promtool rule-test contract](pipeline-spec.md#metrics-corenet-74997504).
No custom PromQL parser or dashboard framework is needed. Notification delivery
and operator runbooks require a live integration check beyond rule evaluation.

### Where metrics are scraped and shown

Checked 2026-10-27; support statements come from Red Hat documentation and need
confirmation from the owning teams.

- OpenShift monitoring cannot use `ScrapeConfig`: the Cluster Monitoring Operator
  sets `scrapeConfigSelector: null` for user-workload Prometheus on `release-4.22`
  and main ([asset](https://github.com/openshift/cluster-monitoring-operator/blob/main/assets/prometheus-user-workload/prometheus.yaml)),
  and the [4.22 support page](https://docs.redhat.com/en/documentation/monitoring_stack_for_red_hat_openshift/4.22/html-single/support_for_monitoring/index)
  lists the `Probe` CRD and any configuration outside the config map reference as
  unsupported. The remaining in-cluster route to an external target is a user-workload
  `ServiceMonitor` on a Service without a selector plus a hand-made EndpointSlice;
  Red Hat documentation does not describe it, so its support status is unknown.
- The Cluster Observability Operator's MonitoringStack (GA in COO 1.5) selects
  `ScrapeConfig` objects in its source, but its API reference does not document them.
  It also documents remote-write and OTLP receivers, which would let an appliance push
  instead of being scraped.
- Grafana was removed from OpenShift monitoring in 4.11
  ([KCS 4605641](https://access.redhat.com/solutions/4605641)). COO 1.5 made Perses
  dashboards GA, reading OpenShift's Thanos Querier, with a Grafana JSON import tool
  ([release notes](https://docs.redhat.com/en/documentation/red_hat_openshift_cluster_observability_operator/1-latest/html-single/red_hat_openshift_cluster_observability_operator_release_notes/index)).
  RHEL ships Grafana with PCP, and ACM observability includes Grafana; whether either
  is a supported consumer here is unverified.
- DX and VPN state live in CloudWatch at 5-minute resolution (`ConnectionState`,
  `VirtualInterfaceBgpStatus`, `TunnelState`). Bringing them into Prometheus needs a
  community exporter (YACE or `cloudwatch_exporter`) with AWS credentials and API
  cost; the alternatives are CloudWatch alarms or a Grafana CloudWatch data source.
  None covers on-prem.

| Option | Fit | Main risk |
| --- | --- | --- |
| User-workload `ServiceMonitor` with a manual EndpointSlice, Perses dashboards, `PrometheusRule` alerts | Only path built from documented components; appliance series sit next to cluster frr-k8s and OVN-K series; `ServiceMonitor` TLS takes a CA, server name and client certificate from Secrets, fitting native mTLS | External-endpoint pattern support unconfirmed; manual endpoints; the scrape can ride the transport it monitors |
| COO MonitoringStack with `ScrapeConfig` static targets | Documented stack with full TLS options | A second Prometheus and Alertmanager to own; `ScrapeConfig` undocumented |
| Push from the appliance to a COO receiver | Exporter stays on loopback | Adds an agent to the appliance payload (decision 10) and an exposed, authenticated receiver |
| Separate Prometheus and Grafana host | Fully flexible | A new component to own, outside the console and alerting |
| Customer-run monitoring | Lowest cost | We ship sample configuration only; integration untested |

Recommend the first option as the default proposal, with the COO MonitoringStack as
the fallback if Monitoring says the external-endpoint pattern is unsupported. Keep
the rule and dashboard sources independent of that choice. Whatever scrapes the
appliance needs an "appliance unreachable" signal distinct from "transport down",
because the scrape path may cross the DX or VPN link it reports on.

The story title says "Grafana dashboards". Ask the PM whether that means Grafana
JSON specifically: Red Hat no longer ships Grafana with OpenShift and Perses is the
supported console UI, so a likely answer is Perses as the primary deliverable, with
Grafana JSON as a secondary export if customers need it. Ask the OpenShift
Monitoring team whether the external-endpoint `ServiceMonitor` pattern is supported,
whether user-workload `ScrapeConfig` is planned, and whether COO `ScrapeConfig` is
supported.

### Rules and dashboards buildable now

The BGP, BFD and interface layers can be written now against the series the 4.22
and 5.x exporters share and node-exporter's default `netclass`/`netdev` collectors.
Facts that shape them, checked 2026-10-27:

- Counter names carry no added `_total`: `frrk8s_bgp_updates_total` (sent) and
  `frrk8s_bgp_updates_total_received` are counters, while
  `frrk8s_bgp_{announced,received}_prefixes_total` are gauges. Session state is 1 only
  when Established, so administrative shutdown also reads 0.
- No collection template configures a BFD peer (every role sets `bfdd=yes` only), so
  BFD series are empty today. Gate every BFD alert on a declared expected session.
- Collection failure removes all BGP (or BFD) series while `up == 1`; one failed VRF
  query drops every BGP series. Alert on expected series missing, not on `== 0`.
- VXLAN and WireGuard devices usually report operstate `unknown`, so
  `node_network_up == 0` while they work. Alert on
  `node_network_info{operstate=~"down|lowerlayerdown|notpresent|dormant"}` for
  expected devices instead.
- The appliance's node-exporter unit enables neither the `systemd` collector (it also
  needs the D-Bus socket) nor a textfile directory, so service-state panels need a
  unit change.

A draft of 14 alerts, about 26 panels and eight `promtool test rules` cases passed
`promtool check rules --lint=all --lint-fatal` and `promtool test rules` with
promtool 3.5.0. The cases cover healthy operation with VXLAN in `unknown`,
exporter down and never-discovered targets, BGP series missing while `up == 1`,
partial collection, counter resets after an FRR restart, unexpected versus expected
BFD sessions in a VRF without BGP, zero accepted prefixes, and interface flaps with a
netclass failure suppressing the missing-interface alert. Alert names, the
`ega-frr-metrics`/`ega-node-exporter` job names and thresholds are proposals.

| Layer | Buildable now | Waits for |
| --- | --- | --- |
| Appliance, VLAN, tunnel | `up`, uptime, `node_network_info` operstate, carrier changes, throughput, errors/drops, MTU for the role's devices (`vxlan{10000+vlan}`, `br-vni*`, `trunk.*`, `wg0` in development) | systemd collector for service state; a selected per-tunnel IPsec source |
| BGP, prefixes, churn | Session state, expected-versus-up, prefix gauges (all families summed), UPDATE rates as a churn proxy, OPEN/NOTIFICATION re-establishment counts | Per-family prefixes (slice 3); owner acceptance of UPDATE rate as churn |
| VNI and MAC | Per-VNI VXLAN device traffic and inventory from node-exporter | VNI, MAC/ARP occupancy and remote VTEPs (slice 4) |
| BFD, DX, VPN, latency | BFD state, down events and packet rates where a session is declared | BFD identity fix before trusting values; CloudWatch for DX/VPN; a latency source |
| Alerts | Exporter down or missing target, BGP series missing, gather errors, session down, expected session missing, flapping, zero accepted prefixes, gated BFD, interface down or missing, node collector failure | VTEP, DF/ES and transport alerts |

Label every frr-metrics and node-exporter target with `appliance`, `role` and `site`
(and `pair` for HA) generated from the Ansible inventory, and join on `appliance`,
never `instance`. Generate the expected sets (`ega_expected_target`,
`ega_expected_bgp_session`, `ega_expected_bfd_session`, `ega_expected_interface`, names
proposed) on the Prometheus side from the same variables as the FRR templates, so
they survive an appliance being down; a textfile on the appliance would vanish with
it. Map CloudWatch dimensions (`VpnId`, `TunnelIpAddress`, `ConnectionId`,
`VirtualInterfaceId`) to the same labels.

Keep rules as Prometheus rule YAML with `*_test.yaml` fixtures and dashboards in one
source format chosen after the PM answers the Grafana question above (Grafana JSON,
which Perses can import, or Perses dashboards as code), in a source directory proposed
as `monitoring/`, and ship them
in the collection only once a consumer exists
([pipeline-spec.md](pipeline-spec.md#metrics-corenet-74997504) proposes the monitoring
role's files). A `check-monitoring` target in `make check` would run `promtool check
rules --lint-fatal` and `promtool test rules`, and a stdlib Python check that each
dashboard parses, has a `uid`, title and schema version, and that every panel query
parses once Grafana variables are substituted. The only new tool is promtool, pinned
in `Dockerfile.ci` and added as
[ci-source.md describes](ci-source.md#how-to-add-a-check); it runs offline.

## Implementation sequence and validation

Each slice needs its own evidence; keep independent fixes separately reviewable.
The owner of 7504 can develop metric contracts and dashboard layouts while the
standalone fix goes through upstream review. Do not wait for every release
decision to write the minimal exporter patch and tests.

The rows are dependencies, not a requirement for one large serial PR. Start
downstream build/runtime canaries after slice 1 plus its necessary shutdown and
access fixes; do not wait for every EVPN/DF metric to land. BGP/BFD dashboards can
be developed against the established-session evidence while their final source
and missing-data contracts are qualified. Full 7504 acceptance requires every
acceptance area, with role/topology applicability explicit; disabling a collector
does not waive a criterion. Outstanding signal semantics need a measured source
or an owner-approved criterion clarification, including route churn and latency.

| Slice | Repository / concrete change | Required evidence |
| --- | --- | --- |
| 1. Standalone serving | frr-k8s: explicit opt-out from Kubernetes auth, unchanged default TLS/auth, CLI documentation and handler/startup tests | No service-account mount, no Kubernetes environment, nonexistent kubeconfig: standalone TLS scrape succeeds; default mode still fails; bad cluster credentials never bypass auth |
| 2. Reliable collection | frr-k8s: status/duration, explicit BFD identity/compatibility, native scrape admission and bounded CLI execution; reuse #507 if merged and evaluate bulk BFD queries | Command/parse failure, duplicate identity and timeout visible; empty success distinct; BFD-only VRF covered; partial BFD read handled; total multi-query budget, excess scrapes and recovery tested; no stranded CLI child/pipe wait; existing status-controller behavior preserved |
| 3. EVPN prefixes | frr-k8s: retain per-family neighbor values and add gauges without changing legacy aggregates | IPv4/IPv6/EVPN-only and mixed sessions; existing metric fixtures unchanged; down/unnegotiated family with absent advertised count; family disappearance, parse errors and peer resets covered |
| 4. L2 VNI/MAC observations | frr-k8s: optional zebra EVPN collector with typed summary parsing and bounded labels | Empty/disabled EVPN, zero-MAC VNI, mixed L2/L3, `n/a`, unknown fields/commands, malformed JSON, disappearing VNI, scale/command budget |
| 5. Local ES/DF and VTEP membership | frr-k8s, and FRRouting only if the agreed semantics require missing daemon data | Local/remote/bypass ES, active/down, DF failover, missing participant, bounded peer labels; no claim that membership proves reachability |
| 6. Red Hat delivery | openshift/frr release branch and its native build pipeline | Upstream source carried downstream; actual built image exposes flags/series and passes architecture/FIPS checks; image publication/digest resolved |
| 7. Appliance/collection | EGA: selected runtime units and role migration, explicit endpoint policy and scrape wiring; requires the exporter lifecycle fixes described above | Approved scraper access path; certificate-watcher failure and blocked-query shutdown/cleanup verified; installed collection paired with image; SELinux-enforcing boot/restart/reboot/upgrade/rollback, registry-unavailable runtime and real BGP/BFD/EVPN series |
| 8. Complete 7504 | EGA dashboard/rule sources and selected AWS/probe integration | Every acceptance area has a measured source; promtool fixtures, live dashboard state changes, failure injection, recovery and delivered notifications |

### First-patch test design

Use ordinary `testing`/`httptest` for branch and server behavior. Ensure standalone
tests assert that the auth/config factory is not invoked, not just that some
HTTP handler is returned. Avoid tests dependent on the developer's kubeconfig,
service-account files or network.

1. No cluster environment and `KUBECONFIG` pointing to a nonexistent file:
   explicit standalone selection serves metrics over HTTPS without a bearer token.
2. Default selection still calls the auth path and errors when configuration is
   absent. An auth-factory error propagates rather than exposing metrics.
3. Authorized/unauthorized/forbidden/backend-error paths remain covered in the
   Kubernetes filter integration or existing cluster e2e lane; test `/livez`
   separately because it intentionally bypasses metrics auth.
4. Existing TLS settings and caller-supplied certificates are honored in both
   modes. Plain HTTP must not start serving metrics as a side effect.
5. Collector values/labels remain unchanged. A fixture scrape is useful for the
   executable path, but final qualification includes actual FRR commands/sockets.
6. Exercise the native image build as well as package build, especially if code
   is split into files. Do not broaden the patch into Helm/default-generated
   manifest changes unless an actual new cluster option requires them.

Useful focused commands from the upstream root:

```bash
go test ./cmd/metrics/... ./internal/tlsconfig
go build -o /tmp/frr-metrics ./cmd/metrics
go vet ./cmd/metrics/... ./internal/tlsconfig
go test -short ./internal/frr -run 'Test(Neighbour|Neighbours|UnnumberedNeighbours|Routes|BFDPeers|VRFs)$'
```

`internal/frr` has a `TestMain` that starts Docker-backed FRR unless `-short` is
set, even with a parser-only `-run` filter. Full upstream `make test` also runs
code/manifests generation and envtest setup. Use those full native gates when
preparing the implementation PR; focused commands alone do not establish full CI
or real-FRR coverage. Upstream CI also checks generated files, Go lint/security,
image builds and Kind e2e. For EGA edits run `make verify OFFLINE=1` as required by
`AGENTS.md`; this document introduces no new source-CI tool or runtime gate.

### Experiments completed during this investigation

The standalone-auth and lifecycle rows below ran against the WIP at the revision
current when each ran (`fdf0421` through `c0dc674`); the 2026-10-26 recheck at
`f62448f` repeated only focused tests and `go vet`, not these probes.

Local experiment files stay outside the public repository. This public plan
contains only this reviewed summary; no raw Jira, credentials or lab inventory.

| Experiment | Result and limit |
| --- | --- |
| Upstream package build, focused collector/liveness/TLS and short-mode parser tests, exporter/TLS `go vet`, on Go 1.26.9 | Passed; metrics main has no tests; parser run excludes Docker-backed integration |
| Unmodified exporter, cluster variables removed, nonexistent kubeconfig | Exit 1 before listener setup, reporting failure to obtain in-cluster configuration |
| Auth WIP: focused unit/race/vet/lint and native Dockerfile builder stage | Passed; all four binaries built. This is not the full upstream CI or cluster e2e suite |
| Auth WIP: native-built exporter in an isolated rootless read-only container, no capabilities or cluster configuration, synthetic vtysh | Both certificate modes served expected BGP/BFD samples over trusted HTTPS; default/explicit-false auth still rejected absent cluster configuration. TLS defaults, explicit minimum version, liveness and mode notice checked. Fixture coverage does not qualify FRR sockets or a release image |
| Same fixture process changed to exit 1 | `/metrics` still returned 200 with FRR session series absent; `/livez` returned 500. Confirms why collector status and real-series checks are required |
| Standalone prototype with cert path only and no private-key path | Listener started despite nonexistent cert path; confirms incomplete-pair fallback |
| Standalone prototype with unbracketed IPv6 bind literal | Exit 1 with invalid-address construction; confirms the `JoinHostPort` follow-up |
| Audit: supplied TLS certificate and SIGTERM | Trusted HTTPS succeeded; the unchanged certificate-watcher path kept the process alive after SIGTERM, while self-signed mode exited. The audit killed the remaining test process explicitly |
| Lifecycle WIP: HTTP drain tests and native-built exporter signal probes | Active-request, listener/watcher-error and forced-close tests passed. With the selected image's init retained, idle SIGTERM/SIGINT exited zero with both certificate modes after a verified HTTPS request. Blocked CLI, real FRR/socket access and appliance lifecycle remain unqualified |
| Audit: actual controller-runtime certificate watcher with files removed before `Start` | Registration failed after its ten-second retry, with no error logged and the initial certificate still available; neither watch nor periodic rereading started. Confirms the need to handle its returned error |
| Audit: native promhttp admission and Go subprocess pipe waiting | With limit 1 and one blocked Gather, excess request returned 503 without another Gather; release restored 200. A 50 ms command deadline took about 1 second with an inherited pipe, versus 70 ms with a 20 ms `WaitDelay`; descendants still required cleanup. Isolates library behavior, not production FRR qualification |
| Audit: private namespace and host-loopback port publication | Container-loopback listener was healthy internally but unreachable through the published port; container-interface listener with host-loopback publication returned HTTP 200 |
| Audit: atomic certificate-file and runtime-directory replacement | An individual file mount retained old content; a mounted directory exposed its replaced file. Recreating a mounted socket-directory pathname left the existing mount on the old directory |
| Audit: real controller-runtime auth filter with a synthetic local review API | Allowed/denied/missing-token/custom-path behavior and cached-versus-fresh outage behavior matched the contract above; no cluster or real credentials used |
| Pinned Red Hat 4.22 FRR image, `frr10-10.4.3-3.el9_8.2`, real daemons in an isolated rootless network namespace | Confirmed daemon startup, executable/user/group paths, both VRF discovery commands and actual FRR JSON. Router required `NET_ADMIN`, `NET_RAW` and `SYS_ADMIN` additions in this lab; this is not a minimal-capability or host-security qualification |
| Separate non-root exporter using that same image, no capabilities, read-only rootfs, shared socket volume, no cluster configuration | Prototype served 21 real FRR samples including BGP/BFD down-state for a synthetic unconnected peer; `/livez` 200. Supports the proposed separate-container runtime, not established peering, SELinux policy or FIPS qualification |
| Real kernel L2/L3 VNIs within that router namespace | Verified a zero-MAC L2 VNI remains in the summary, L3 `numRemoteVteps` is `"n/a"`, summary/detail field shapes differ and BGP VNI output includes global metadata |
| Real BFD-only VRF and bulk BFD commands | Session existed in BFD output while both BGP discovery commands omitted the VRF. Unfiltered BFD peers and counters included it with explicit VRF/session fields |
| Audit: two Red Hat FRR routers on a private internal rootless network | Established eBGP with IPv4/EVPN families and BFD; observed a remote VTEP and advertised/received family counts. No application VXLAN forwarding or DF/HA qualification |
| Audit: peer removal/recreation with the non-root exporter kept running | BGP/BFD scrape state changed 1 → 0 → 1; prefix aggregates matched the summed daemon family values. This used stable named socket storage, not the image unit's directory-removal lifecycle |
| Audit: one up single-hop and two down multihop BFD sessions sharing peer/VRF | Registry reported duplicate metrics; partial HTTP 200 retained a down-state sample. Confirms the need for endpoint identity and validation before status/scope changes |

Test processes, containers, socket volumes and the private test network were
removed. FRR implementation lives in the linked WIP fork; this planning branch
ships no runtime artifact. Cluster tests, actual release-image rebuild/publication,
bootc/SELinux/FIPS qualification, blocked CLI cleanup and scale/fault injection
remain implementation work.

## Evidence and open questions

No matching standalone-auth PR was found in the searches used on 2026-10-22, and
a 2026-10-26 issue search of `metallb/frr-k8s` found none either; those are search
observations, not proof that parallel work does not exist. The upstream pull-request
template asks for an issue, with agreement on the approach, before a non-trivial
change, so slice 1 was filed as #518 (the template's link points at `metallb/metallb`)
and opened as draft #519 on 2026-10-26, both revised 2026-10-27; later slices need their
own issues first. Upstream issue
[#506](https://github.com/metallb/frr-k8s/issues/506) tracks the VRF-listing cost
that #507 addresses.
[openshift/frr #141](https://github.com/openshift/frr/pull/141) is an open sync PR
at `f31f540a`; its changed files did not include `cmd/metrics/exporter.go`.
Recheck it and upstream #507 before proposing these patches upstream. Downstream's
`OWNERS` identifies reviewers/approvers; coordinate the proposed behavior there
and upstream rather than inferring approval from this plan.

Upstream state on 2026-10-27: main is `58664da`; #506, #507, #518 and #519 are open
with no maintainer comment on #518/#519, and CI on #519 awaits workflow approval.
Unlabelled issues go stale after 30 inactive days and close 10 days later, so #518
needs activity before about 2026-11-25. In
[#420](https://github.com/metallb/frr-k8s/issues/420) a maintainer answered a request
to manage externally run FRR by restating the project's premise of a shared FRR on
Kubernetes nodes, so keep #518 framed as reusing the exporter.
[#513](https://github.com/metallb/frr-k8s/issues/513) (2026-10-22, no replies)
proposes Grafana dashboard and alert-rule subcharts for the frr-k8s chart, with
BGP/BFD session and NOTIFICATION alerts and promtool tests; it overlaps the BGP/BFD
layer of this story, so coordinate there rather than duplicate. The merged
[EVPN design](https://github.com/metallb/frr-k8s/blob/58664da64bb9388afc61009261524d6591b745f7/design/basic-evpn-support.md)
leaves its Metrics section as "TBD.", which is the natural place to propose the EVPN
collector. Downstream `openshift/frr` main promotes to 5.1, and release-5.1 and
release-5.2 still equal main at `567c9101`, so an upstream change synced before the
5.1 branch cut reaches 5.1 without a carry; after it, a cherry-pick needs a bug.

Proposed upstream order, each with an issue first where the change is not an
obvious bug:

1. The SIGTERM fix above: an unambiguous bug with real-binary evidence that matches
   the other binaries' idiom. It touches `exporter.go`, so rebase #519 after it.
2. The vtysh stderr fix, after or rebased onto #507, which edits the same file.
3. A ping on #518 around 2026-11-03 if it is still quiet.
4. Slice 2 as an issue, then additive per-collector status and duration gauges,
   then command deadlines and admission control; BFD identity needs agreement first
   because it changes existing series.
5. An EVPN metrics issue against the design's TBD section, linked from #513.

FRR 10.6.2's real `show evpn vni json` matched the 10.4.3 assumptions above
(numeric L2 `numRemoteVteps`, `"n/a"` for L3, the same keys, plus additive `vlan` and
`bridge`); `show bgp l2vpn evpn vni json` still mixes global keys with VNI-keyed
objects and reports `inKernel` as a string.

Asks, by addressee:

- **frr-k8s maintainers:** the scope and flag shape questions on #518, and whether
  #513 should carry the BGP/BFD dashboards and alerts.
- **openshift/frr owners:** which 5.x branches carry slice 1 and the bug fixes, and
  the 5.1 branch-cut date.
- **Decision 10 owner:** the embedded 4.22 `frr-metrics` as the interim payload,
  the 5.x release build, and whether running that OpenShift payload component on a
  RHEL 10 bootc host is supportable.
- **Decision 16 owner:** the metric contract, including MAC occupancy as the
  learning view, UPDATE rate as churn, and VTEP and DF/HA semantics.
- **CORENET-7499 owner (unassigned):** the exporter swap, teardown and e2e
  validation split with 7504.
- **PM:** whether "Grafana dashboards" means Grafana JSON or Perses, and the
  supported topology, version matrix and convergence thresholds.
- **OpenShift Monitoring:** support for external-endpoint `ServiceMonitor`s and for
  `ScrapeConfig` in user-workload monitoring or the COO MonitoringStack.
- **Network and security:** the scrape path to each appliance (in-band or
  management), certificate issuance and rotation, and the AWS metric source,
  credentials and latency measurement.

Keep paths, cited source snapshots and this document's section headings stable.
Update evidence after each slice, distinguish proposed names from shipped
interfaces, and record actual approval in the existing decision gates rather
than treating this plan as an approval record.
