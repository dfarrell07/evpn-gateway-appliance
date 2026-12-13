# End-to-end CI

What EVPN must do, what tests prove today and where each missing proof goes, climbing five steps
from least blocked to most, with each test on the lowest step that can carry it and no step waiting
for a later one. Reviewers: the open PRs to review now, and the order the drafts follow once
they land, are in [step 3](#3-ci-without-aws). Image boot, AMI
import and release gates stay in the
[BIB contract](bib-configuration-spec.md#disk-validation-and-aws-lifecycle) and the
[pipeline plan](pipeline-spec.md#3-integration-gates-and-test-infrastructure).

| Step | Needs | Adds |
| --- | --- | --- |
| [1. By hand, now](#1-by-hand-now) | podman | Source, input and fake-AWS tests |
| [2. Emulation](#2-emulation-local-kind-and-vms) | A Linux host, a pull secret, a pinned OpenShift FRR image | Real kernels: control plane, traffic, failures |
| [3. CI without AWS](#3-ci-without-aws) | Reviewed PRs | The same tests on every code PR |
| [4. AWS by hand](#4-aws-by-hand) | An AWS account and a bootable appliance (not ready yet) | Real Transit Gateway, VPN, Direct Connect, AMI |
| [5. CI on AWS](#5-ci-on-aws) | A Test Platform account | Those, repeated |

## Where it stands

Checked against `main` at `bc8fb66a` on 2026-12-12. Broken now: rows marked **fails today**, a
redeploy from a fresh execution environment (EE, #73) and FRR on a new AWS deployment
([step 4](#4-aws-by-hand)). Every other gap is missing proof.

Done means every row below is **yes**, or its Add cell names what it waits for: hardware, a step 4
run, a product story, an upstream FRR release or an owner's budget. Step 4 is done when one run provisions, deploys, passes the health check,
passes traffic both ways, raises and clears a tunnel alert, and tears down leaving nothing; step 5
when that run needs nobody.

## Coverage

A data-plane or failure behaviour is covered when a test sees it in kernel state or packets, not only in BGP. **yes**
means every code PR asserts it on `main`, **weak** that less is asserted than the row says, **no**
that nothing asserts it. "Add" is the missing test and where it runs; `#N` is an open PR, and a
*draft* `name` is branch `e2e/name` on
[the author's fork](https://github.com/dfarrell07/evpn-gateway-appliance/branches/all?query=e2e%2F),
not yet a PR. Each Add cell ends with what turns the row to **yes**, or why it stays weak. Jira
keys are CORENET stories; criteria with no row are [not covered here](#not-covered-here). A
*stretch* is one VLAN carried to AWS as one VNI; the *relay* is the FRR router between the
appliances and the workload cluster.

Already asserted on every PR: sessions through the relay (`emulated`, 7508); workload peering with CUDN,
VTEP and RouteAdvertisements accepted (`kind`, 7512); Ethernet Segment membership and designated forwarder (DF) election
(`multihoming`, 7502); WireGuard and IPsec carrying the fabric, and IPsec losing both tunnels,
failing over and filtering AWS prefixes (`emulated`, `ipsec`, 7500).

### EVPN control plane

| Must work | Today | Add | Jira |
| --- | --- | --- | --- |
| Each VNI has exactly the expected Type-3 VTEPs, Type-2 MAC/IPs and route targets, and next hop still the originating VTEP across all three ASNs | weak: any VTEP address passes; Type-2 only in `multihoming`, `ipsec` and one `kind` pod; route targets not read; next hops inferred from traffic | [*draft* tighten-routes][tighten-routes]; #61. Yes after both | 7513, 7517 |
| Invalid VNIs, ASNs or transport settings, and a multihoming pair sharing an on-prem ASN, are refused before deploy | weak: Molecule `validation` contract cases; both roles refuse a shared ASN, no case | [*draft* shared-asn][shared-asn]. Yes after it | 7499, 7502 |
| Every BGP session recovers from a reset | weak: an FRR kill passes once any one session returns | [*draft* prefix-limit][prefix-limit] (each relay session); appliance and relay FRR crashes in `kind` (still owed); IPsec underlay sessions in `ipsec`; each reset under numbered traffic (a relay reset once stalled traffic for about 120 s with every session back up). Yes once every hop is reset somewhere | 7517 |
| A withdrawn MAC leaves BGP and the kernel | weak: only a failed link's per-segment route | [*draft* prefix-limit][prefix-limit] (cuts one host's port and flushes its local neighbor and FDB entry by hand, so natural ageing is unmeasured; the workload must lose the Type-2 routes, VXLAN and bridge entries and the learned neighbor, keep its flood entry, then relearn). Yes after it, for a forced withdrawal | 7513 |

### Data plane

| Must work | Today | Add | Jira |
| --- | --- | --- | --- |
| Known unicast both ways between real endpoints, pods included | weak: `multihoming`, `ipsec` lossless to a simulated workload; `emulated` tolerates 50%; `kind` reaches one pod from on-prem only | *drafts* [tighten-routes], [kind-host-pod]; [*draft* kind-pod-traffic][kind-pod-traffic] (UDP both ways; kind-host-pod's HTTP covers TCP). Yes after all three | 7513, 7516 |
| The kernel forwards only where BGP says, with no data-plane learning | weak: `ipsec` checks a rejected prefix stays out of the kernel; per-VNI bridge FDB entries and the kernel next hop after failover are not read | *drafts* [kind-host-pod], [pr-multihoming]. Yes after both | 7502 |
| Broadcast, unknown unicast and multicast reach each member once and never return to their segment | no | [*draft* pr-multihoming][pr-multihoming] (one broadcast per stretch reaches the edge once after each takeover; its multicast probe is still owed); numbered frames during takeover; a broadcast and a multicast probe sent from the edge return zero copies through the peer appliance. Unknown unicast needs its own check; 7784 leaves it out. Stays weak until 7784 fixes duplicates on the edge | 7502, 7516, 7784 |
| ARP is answered locally; the anycast gateway survives takeover and its MAC never moves | weak: suppression flag and shared MAC read | [*draft* arp-suppression][arp-suppression] (`emulated`: on-prem ARP answered without crossing VXLAN, crossing again once withdrawn); [*draft* pr-multihoming][pr-multihoming] (no MAC move, duplicate flag or remote entry for the gateway on all three stretches after deploy and each takeover; reachability from the pod on the first stretch only). Yes after both; weak until a pod reaches the gateway on the other two stretches too | 7502, 7516 |
| One stretch's frames and routes never appear on another, and only configured VLANs enter a VNI (L2) | no: untagged frames reach every VNI, **fails today** | [*draft* l2-isolation][l2-isolation] (fix, frames, foreign route target, stray VLANs); [*draft* kind-day2][kind-day2] (broadcast). Yes after both | 7498, 7508, 7513 |
| Stretches cannot reach each other by routing (L3) | no: the appliance routes between them, **fails today** | A product fix, then probes in `emulated` and `kind`; #61 tests it behind its own forwarding drops. Yes after the fix | 7508, 7513 |
| A MAC/IP moves between on-prem and cloud and between nodes, a GARP updates remote entries, and a flow survives cutover and rollback; duplicates are detected | no | #83 (edge to edge); [*draft* mac-move][mac-move] (`emulated`: higher sequence number, nothing to the old port, duplicate flag after five moves in 180 s, FRR default, no freeze); `kind`: pod and VM moves with a GARP and a flow running. Yes after mac-move and the `kind` moves | 7518 |
| Spanning-tree BPDUs and LLDP from on-prem stay on their segment, or what crosses is documented | no | [*draft* l2-control-frames][l2-control-frames] (`emulated`: tagged PVST+ and tagged 802.1D BPDUs cross their stretch; the bridge runs no STP, so this is expected and asserted; LLDP stays link-local and untagged BPDUs reach no VNI); again with #83. Yes after it | 7516 |
| Full-size frames pass or are dropped as documented (don't-fragment, MSS); the CUDN MTU is the inner MTU | no | *drafts* [pr-dx-ipsec] (1500-byte don't-fragment pings over the stretch, both ways, in `dx`), [budget-frames] (`emulated`, `ipsec`) and [kind-pod-traffic] (from a pod); `kind` reading the CUDN MTU is still owed; then in `dx`, `ipsec` and `kind`: UDP at the inner MTU delivered while one byte over is dropped unfragmented, and a TCP SYN captured on both sides of the appliance, its MSS above the inner MTU minus 40 going in and at most that coming out, in both directions, with ICMP fragmentation-needed blocked (a transfer that merely finishes proves nothing). Stays weak until 7709 enforces MSS and don't-fragment | 7508, 7514, 7516, 7520, 7709 |
| A pod moved by a node drain is reachable again | no: the `kind` pod is a bare pod, which a drain deletes | `kind`: run it under a Deployment, drain its worker, require the new pod's Type-2 route, the old pod's Type-2 route and remote FDB entry gone, and traffic both ways. Yes after it | 7512, 7519 |
| Passing the BGP prefix limit drops the session, is reported, and recovers once the limit is raised and the session cleared (no restart timer) | no | [*draft* prefix-limit][prefix-limit] (lowers the limit on one relay peer; the appliance's own limit is not tested). Stays weak: health check and alert report the peer down, not why | 7519 |

### Redundancy and failure

| Must work | Today | Add | Jira |
| --- | --- | --- | --- |
| LACP bundle, uplink, access link or appliance loss, and each rejoin (startup delay, DF return) | weak: traffic checked after convergence only | *Drafts* [tighten-routes] (access-link and appliance outages; the rejoin after each is not measured) and [pr-multihoming] (each link and relay fault), with numbered traffic; #87 (a MAC present before the ES attaches is flushed; its lab seeds a static entry). Yes once measured loss bounds replace today's guesses; cable pull needs hardware | 7502, 7519 |
| Aliasing and mass withdrawal move silent MACs before relearning | weak: per-segment withdrawal checked; moves only after a priming ping | `multihoming`: both appliances carry flows; fail a link, send only toward silent MACs. Yes after it | 7502 |
| Relay loss and relay HA, with BGP ECMP toward both relays | no | #49; [*draft* pr-multihoming][pr-multihoming]; both relays' paths installed (no PR reads them); `ipsec`: stop the relay with numbered traffic, so tunnels and traffic survive and BGP recovers when it returns. Yes after all four | 7503 |
| FRR restart, graceful restart (stale routes expire, BFD loss flushes them), power loss and cold start | weak: recovery after a restart, no loss bound (lab: full graceful restart lost 189 echoes, the last one 300 s after each appliance restart on FRR 10.6.2; about 2 echoes on 10.4.3) | #74 (recovery after restart, in helper-only graceful restart: the pinned FRR 10.4.3 has no EVPN graceful restart), with numbered traffic through an appliance and a relay FRR restart in `emulated`, `ipsec` and `dx` ([*draft* frr-restart-loss][frr-restart-loss], `emulated` only so far; it passes on the pinned 10.4.3 and fails only on a 10.6 build with full graceful restart), losing echoes in one run of at most 20 s, measured from the first to the last lost echo (lab with #74: last loss 16 s after the restart); hard kill and cold start of a VM; after a relay kill, routes through it leave the kernel within the BFD detect time in `multihoming`, where BFD runs. Stale-timer expiry waits for a restarting-capable peer on an FRR with EVPN graceful restart. Yes after these, weak on the timer and on the pinned FRR | 7502 |

### Transports and AWS

| Must work | Today | Add | Jira |
| --- | --- | --- | --- |
| IPsec: nothing for the VPC leaves unencrypted | weak: lab routes only; a more-specific uplink route sends it in the clear ([source audit](source-audit.md)) | Egress filter with 7511, then capture with such a route. Waits for 7511 | 7511 |
| IPsec: one of an appliance's two tunnels lost (losing both is asserted) | no | [*draft* pr-dx-ipsec][pr-dx-ipsec] (an orderly delete, and a silent cut of IKE and ESP to one endpoint with numbered traffic both ways, losing echoes in one run no longer than the BGP hold time plus twice the DPD delay plus the retransmit timeout; lab: last loss 31 to 77 s after the cut). Yes after it | 7500 |
| IPsec: the negotiated suite ([step 4](#4-aws-by-hand), check 1); IKE rekey, NAT traversal, key or endpoint change under traffic | weak: unit tests of tunnel replacement against fakes; the `ipsec` simulator has no NAT | Proposed: `ipsec` reads the negotiated proposal, and runs behind an emulated NAT hop (NAT-T) with an IKE and a Child SA rekey (forced, or short lifetimes on the simulator: a natural rekey comes 51 to 55 minutes in), a key change and an endpoint change under a flow. Yes after these; AWS's side in [step 4](#4-aws-by-hand) | 7500, 7514, 7520, 7708 |
| VXLAN runs directly between VTEPs, bypassing the relay | weak: only that the relay has no VXLAN device | Count UDP 4789 at both VTEPs and the relay in `ipsec` and `dx`. `kind` sends the workload CIDR through the relay by design, so there the relay may carry the packets but terminates no VXLAN. Yes after it | 7512, 7514, 7520 |
| Preflight refuses a small MTU and unacknowledged internet mode and audits workload MTU; blocked UDP fails the deploy's tunnel checks (decision 22, recorded in open [#56](https://github.com/openshift/evpn-gateway-appliance/pull/56)) | no | #56, with a refusal case per transport; #57 for Direct Connect; blocked UDP in `ipsec`, after deploy. Yes after them | 7501 |
| Direct Connect: virtual-interface checks, MTU and uplink faults | weak: `multihoming` over a lab underlay drops the uplink | #57 (fake AWS and `dx`); [*draft* pr-dx-ipsec][pr-dx-ipsec]. Yes after both; real VIFs in step 4 | 7501, 7708 |
| AWS API: create, retry, wrong existing route, teardown leaves nothing and spares other projects | no | [*draft* vpn-offline][vpn-offline] (partial-failure retry, an already-correct return route, project-scoped lookups and teardown; a wrong-target existing route is not yet exercised), extended to VPCs and instances, including an internet gateway left detached by a failed attach (#81), whose teardown must still delete the VPC; a second project's resources survive teardown. Yes after both | 7500, 7499, 7787 |
| A down AWS tunnel or a broken fabric fails the health check | no | [*draft* vpn-offline][vpn-offline] (fake `vpn_status` replies: a transient DOWN is retried, a persistent one fails); [*draft* health-negative][health-negative] (a relay VXLAN device, FRR stopped on an appliance and a shut neighbor each fail the check, then it passes again). Yes after them; the real alert in step 4 | 7500 |

### Lifecycle, security and operations

| Must work | Today | Add | Jira |
| --- | --- | --- | --- |
| Redeploy changes nothing; configuration survives reboot; teardown is clean | weak: few unchanged reruns, "reboot" restarts a container, a fresh EE rotates WireGuard keys; known leftovers: the IP-forward sysctl file stays after teardown and a VPC CIDR change leaves old policy rules | #73, #88; *drafts* [ipsec-rerun], [emulated-teardown] (it also tears `multihoming` down, redeploys, rechecks the Type-4 routes and DF role, and fails on leftover `evpn mh` settings, the #88 bug), [config-changes]; then a rerun comparison in `emulated` and `multihoming` under numbered traffic (on `main` each `emulated` rerun from a fresh EE lost 11 to 15 echoes, #73; FRR reconciliation always reports a change, so not Molecule `idempotence`) and a VM reboot after which a fresh MAC's Type-2 reaches the peer. Yes after all of them | 7499, 7510 |
| A stretch or CUDN added or removed while others carry traffic; a removed VNI, VTEP or CUDN leaves BGP and the kernel | weak: Molecule changes one appliance, no traffic | #61 (its `multi-vni` scenario adds, deletes and recreates a stretch's CUDN, and checks the pod routes withdraw); *drafts* [kind-day2] and [kind-recreate] keep only what #61 lacks, so fold them into its lifecycle once it lands: broadcast on the new stretch, Type-3 and kernel flood entries withdrawn and restored, and one lossless VM-to-pod stream on another stretch through the CUDN's deletion and recreation (traffic during the stretch addition and VTEP removal is still owed); `kind`: remove one of two VTEPs, require only its entries gone. Yes after #61 and these, with traffic on the others | 7513 |
| Upgrade and rollback of an appliance pair without losing traffic; failed validation rolls back to the prior image | no | #62 (two bootc appliances), plus traffic across the serial upgrade. Yes once its lane runs in CI, which needs KVM: the runner is a virtualized `m6i.xlarge` without `/dev/kvm`, so a metal or nested-virtualization instance type is an owner's cost call. VM hard-kill, cold-start and reboot checks (rows above) need the same runner | 7510 |
| Metrics served only to allowed clients, DF and tunnel series; alerts fire and resolve | weak: scraped with authentication off; rules unit-tested on synthetic series | [*draft* monitoring][monitoring] (`emulated`: node_exporter on loopback, the rules' series served, EGABgpSessionDown only with a session shut); a remote scrape refused; Prometheus holding a peer down; `multihoming`: DF series and alert once 7763 ships; `ipsec`: tunnel series once 7764 ships. Stays weak until 7751 adds authentication | 7751, 7763, 7764 |
| Secrets stay out of logs and artifacts | weak: one marker in `ansible.log` | [required-results] (once its exit trap is installed, the log and artifacts are scanned on every exit for the test pre-shared key marker and private-key formats); extend it to every artifact of passing and failing runs and to the WireGuard private keys, grepping for the run's own key values. Yes after it | 7500, 7511 |

### Not covered here

| Criterion | Why | Owner or wait |
| --- | --- | --- |
| BGP authentication, peer and endpoint restriction (a host firewall), SSH key rotation, bridge exposure review, IPsec fail-closed from boot | Missing from the product ([source audit](source-audit.md)) | 7511 |
| FIPS mode on image mode | An image assertion, not a network test | [Image contract](containerfile-refactor-spec.md#required-outcomes), 7511 |
| Broadcast-storm containment | The product configures no storm control | 7519 |
| NetworkPolicy and ClusterIP return traffic across a stretch | A networking-spec handoff proposal; no story names a test for it | 7513 owner |
| A second workload cluster with a distinct ASN; route isolation between clusters | The relay expects one workload ASN | 7517 |
| A VPN backing up Direct Connect | One transport per deployment | 7498 |
| Physical trunk, VMware port security, cable pull, line rate | Needs on-prem hardware | 7774, 7502, 7520 |
| Supported OCP release, drain on real nodes, OCP update under traffic | Needs a bare-metal OpenShift lab | 7512, 7518, 7519 |
| Approved, pinned FRR and node-exporter images; the extracted metrics binary | Image and payload checks | [Pipeline plan](pipeline-spec.md#runtime-payload-corenet-7505), 7505 |
| Throughput and latency baselines, convergence time and MAC scale, per-transport limits, the WireGuard relay bottleneck, VPN ECMP | Measurements on AWS and hardware; report, gate once budgeted | 7501, 7519, 7520, 7523, 7524 |
| AAP templates, surveys, GitOps, RBAC, approval | Own story, [#80](https://github.com/openshift/evpn-gateway-appliance/pull/80); reuses these labs | 7509 |
| A Molecule scenario for every role | Own story | 7667 |
| Publishing, documentation, Automation Hub, and the security and release reviews | Not tests | 7499, 7512, 7522, 7524 |
| Type-5 routes, L3VNIs, IPv6, dual stack | Outside what the product configures | None |

## 1. By hand, now

No special host or pull secret; the last two lines need the
[collection prerequisites](../../../ansible/README.md#prerequisites-control-node), and an inventory
with no hosts passes without checking anything. #56 (`check-ansible-preflight`), #57 and vpn-offline add
fake-AWS runs to `make check`.

```bash
make check OFFLINE=1   # lint, build, sanity, unit tests, IPsec render, alert rules
(cd ansible && ansible-playbook -i <inventory> playbooks/validate_inputs.yml)   # no host touched
(cd ansible && molecule test -s evpn_onprem_appliance/validation)   # needs molecule and the collection on the Ansible path (`test/e2e/entrypoint_molecule.sh` shows how CI sets it); controller only; shared-asn adds its case
```

## 2. Emulation: local, kind and VMs

One x86_64 Linux host (arm64 has no CI lane; [#72](https://github.com/openshift/evpn-gateway-appliance/pull/72) fixes its e2e tooling) with rootful podman (`podman.socket` started), a pull secret and a
digest-pinned OpenShift FRR image (`FRR_IMAGE`) with `--disable-metrics-auth`;
build and run as in the [test README](../../../test/e2e/README.md#usage). The shipped
`frr-metrics.service` serves on 127.0.0.1 and needs it ([image README](../../../image/README.md)). A pass
is lab evidence, not OpenShift or AWS qualification.

Labs on `main`: `emulated` (one appliance, relay and simulated workload, eBGP across three ASNs),
`kind` (the appliance and relay with a kind cluster running OVN-Kubernetes EVPN), `ipsec` (two
multihomed appliances over IPsec to a simulated AWS VPN endpoint), `multihoming` (two appliances in
Direct Connect mode, one Ethernet Segment, LACP edge) and Molecule (the roles alone).
`ipsec` and `multihoming` need an EL10 kernel (a VM will do): current Fedora kernels reject FRR's
multihoming forwarding entries, so the lanes can pass there with every flooded echo returned twice and only EL10 results count for forwarding. PR branches add `dx` (#57), `multi-vni` (#61), `two-edge` (#83), relay failover to `multihoming`
(#49) and an upgrade harness for two bootc appliances (#62). Drafts run the same way.

## 3. CI without AWS

Every code PR runs `make check`, Molecule and every `test/e2e/scenarios/*.env` (the last two on a
Test Platform RHEL 10 EC2 instance, no AWS of ours); a merged scenario joins with no release change.

Review now: open PRs #49, #56, #57, #61, #62, #72, #73, #74, #81, #83, #87, #88 and #90. The drafts are
offered after #49, #70, #84, #85, #86 and #91 land, in this order (by branch name; a stacked draft
follows its parent):

1. [required-results] (fails a full run of a scenario that skipped any of its required checks, and
   keeps failure diagnostics), then [emulated-teardown] on it, after #88 (its `multihoming` and
   `ipsec` checks fail without that fix).
2. [tighten-routes], the base of most drafts below.
3. Independent: [arp-suppression], [budget-frames], [shared-asn], [health-negative], [ipsec-rerun],
   [config-changes], [vpn-offline], [monitoring], [frr-restart-loss]; then [l2-isolation], then [l2-control-frames] on it.
4. On tighten-routes: [prefix-limit], then [mac-move] on it; [kind-host-pod], then [kind-pod-traffic] and
   [kind-day2] on it, [kind-recreate] on kind-day2; kind-day2 and kind-recreate also after #61, trimmed to what its
   lifecycle lacks.
5. Also on tighten-routes: [pr-multihoming] (after #49, and #57 if that lands first; about 1,400 lines, kept whole because its
   checks run in #49's kind lane) and [pr-dx-ipsec], offered as two PRs: its IPsec half (one tunnel
   lost, relay path) after #88, its Direct Connect half after #57, adding `dx-mtu` and
   `dx-carrier-loss` to the `dx` scenario's required results.

[aws-frr-fixture] serves [step 4](#4-aws-by-hand) only and changes no CI, so it is run from its
branch and not offered as a PR yet.

The rerun comparison in `emulated` needs #73 first (a redeploy from a fresh EE
then keeps WireGuard keys; `multihoming` runs none). Drafts that edit the same file (an `emulated.env` line, a Molecule
`converge.yml`, the `ipsec` simulator) need a small fix from whichever lands second, as do
vpn-offline, shared-asn and required-results against #57. config-changes also breaks when #57 lands (its Molecule
teardown switches to Direct Connect without `next_hop`, which #57's argument spec rejects, and switches transport without a
teardown), and #87 conflicts with pr-multihoming at the tail of `workload.yml`. #57's `render-multihoming.yml`
assumes one relay and #49 adds a second, so whichever lands second adapts it and runs the combined
`multihoming` lane; pr-multihoming rebases onto the result. #85's on-prem validation requires exactly one
host in `cloud_infra` (tested: a two-relay inventory stops with "Define exactly one relay host in
`cloud_infra`"), so #49's relay-a/relay-b inventories fail once #85 lands. That limit is for #49 and #85 to settle.

Open PRs #70, #84, #85, #86 and #91 change the health-check files, inventory names, shared
entrypoint and teardown that several drafts touch; drafts are rebased onto them before they are
offered.

After that, each remaining Add cell runs by hand first and gates once merged; periodics report
numbers until an owner sets a budget.

Rules:

- Each scenario runs `deploy.yml`, health check included, from the test EE as AAP does, then
  test-collection checks. No pytest layer is proposed (the CI image keeps pytest and testinfra for the role tests);
  the lane row in [kickoff-decisions.md](kickoff-decisions.md#already-settled) stays a proposal until it has an owner.
- required-results makes each scenario list under `required_results` the `EGA_RESULT` line that
  ends each defining check, so a full run fails if any listed check was skipped. Each new check
  ends with its own line and is listed in the scenarios that must run it. Whichever of it, #57
  (`dx`), #61 (`multi-vni`) and a new scenario merges later supplies the lines.
- A new check joins an existing scenario unless it needs another topology or deploy configuration;
  a negative check (no leak, no cleartext, refused) first shows the probe working, and a poll over a list that must hold peers or routes fails when it is empty.
- Numbered traffic runs through each data-path fault (link, appliance, tunnel, relay) and each BGP reset or FRR restart, which can stall forwarding while sessions are up: a path that
  should survive loses nothing; one that should recover loses echoes in one run, measured from the
  first to the last lost echo, no longer than the bound its check states. Waits poll for a state up to a stated deadline; a check
  of traffic, counters or routes runs once, except a warm-up echo; no job is rerun past a flaky
  check.
- A fault test removes its fault in `always`, then waits for tunnels, sessions and traffic.
- Failed runs keep FRR and IPsec journals and kernel state, never `ip xfrm state` (keys) or
  kubeconfigs.
- One Prow job runs every scenario in turn; split it with `EGA_SCENARIOS` before it nears its
  time limit, rather than drop scenarios.
- Each test PR shows each new check failing against the break it targets (fix reverted, feature
  off or fault left in) and passing three times in a row on fresh RHEL 10 x86_64 labs with the CI
  image (five for timing-bound fault tests), labelling runs elsewhere; it justifies any retry it
  keeps and links a CI rehearsal once its scenario gates.
- Proposed: a nightly periodic job runs each scenario five times on `main` and reports every failure; a 3-in-8 flake such as the #88 teardown failure passes three runs in a row about one time in four.
- Run one lab per host: a loaded host drops BGP sessions and turns a pass or a break-it run into noise.

## 4. AWS by hand

Your own AWS account, nothing from Test Platform; on an existing deployment run only
`health-check.yml` and tear nothing down. For a disposable run, follow the
[collection README](../../../ansible/README.md#quick-start-from-a-source-checkout) with
`tunnel.type: ipsec`, and:

- **Appliance.** Launch it on EC2 yourself from an appliance AMI once one boots there (its SSH
  access is [unproven](source-audit.md)) or stock EL10 with the aws-frr-fixture draft, since the
  CentOS hosts provisioning creates lack the image's FRR service. Its Elastic IP (record the
  allocation ID), behind EC2's one-to-one NAT, is `evpn_aws_infra_vpn_customer_gateway_ip`. List it
  under `onprem_appliances` before provisioning, which rewrites the inventory (keep per-host
  settings in `host_vars`): with none listed, the control node is configured as the appliance.
  Leave `trunk_interface` at `trunk0`, which the simulator creates.
- **Inputs.** Set `evpn_aws_infra_admin_cidr` (empty fails preflight). Once
  [#56](https://github.com/openshift/evpn-gateway-appliance/pull/56) merges, the transport preflight at the
  start of `provision-aws.yml` also needs, for IPsec, `evpn_health_check_accept_internet_mode_limits: true` and
  `evpn_health_check_workload_mtu` of at most 1388; left at 0, the MTU is read from a cluster, which a
  standalone workload does not have. Also set an unused
  `evpn_aws_infra_project_name` (default `evpn-poc`): `teardown-aws.yml` selects by the `Project`
  tag alone, so a shared name tears down the other deployment too.
- **Simulated on-prem and workload.** Install the [test collection](../../../test/ansible/README.md),
  give the appliance a host namespace per stretch before deploying (the
  `evpn_onprem_appliance_sim` role, not `simulate`, which for IPsec adds an emulated AWS endpoint)
  and, after provisioning, add the workload router to `cloud_workload` (empty: peers come from a cluster) with
  `ansible_host`, `private_ip` and `ansible_user: ec2-user`, then run the test collection's
  `deploy_workload` before the production deploy. With the fixture, run its `install_frr_fixture.yml` first with `frr_fixture_hosts` naming the groups
  (it replaces the default; leave out `onprem_appliances` for an AMI appliance, which the fixture
  refuses), or set `evpn_aws_infra_router_ami` to the appliance AMI before provisioning. This
  qualifies the transport, not a path to a pod.
- **Teardown.** `teardown.yml`, the test collection's `teardown` if you simulated, then
  `teardown-aws.yml`; terminate the appliance and release its Elastic IP, then check only this
  project's resources are gone and nothing is left. Provisioning is not rerunnable until
  [#81](https://github.com/openshift/evpn-gateway-appliance/pull/81) merges, and then only for the VPC and
  subnet: a full rerun can still create a second Transit Gateway and instances, so tear down first.

Run the base run first; checks 2 to 4 need it to pass. After each fault, restore both tunnels and check health before the next.

1. **Base run.** Health check; read both tunnels with `GetActiveVpnTunnelStatus` and check the
   negotiated IKEv2, AES256-GCM-16, DH14 and SHA2-256 PRF on the customer gateway
   ([VPN plan](site-to-site-vpn-plan.md)). On one
   stretched VLAN, ping and TCP from the on-prem namespace to the workload VTEP's `cloud_gateway` on
   `br-vni<10000+vlan>`, and back from that address. Hold one of the two tunnels down and repeat.
2. **Alert.** With the [Grafana alerts](../../../monitoring/README.md), hold a tunnel down until
   `EGAVpnTunnelDown` fires (typically 15 to 20 minutes); restore it and see it clear.
3. **Rekey.** Force an IKE and a Child SA rekey on the appliance with a flow running; it survives.
4. **Tunnel replacement.** `aws ec2 replace-vpn-tunnel` mid-flow; the other tunnel carries it.
   Pass once the replaced tunnel's Child SA, BGP session and AWS status are all up again.
5. **Direct Connect.** Its own start, after #57: an existing customer virtual interface and gateway,
   then the Transit Gateway return route, traffic both ways and the MTU.
6. **AWS to a pod.** Needs an OpenShift cluster with EVPN reachable from the workload VPC and an
   empty `cloud_workload`: the base run's probes against a pod on the matching stretched CUDN, with the worker's return
   route to the on-prem VTEP prefix ([setup-cluster.sh](../../../test/e2e/kind/setup-cluster.sh);
   7512, 7514).

OpenShift EVPN is supported only on bare metal, so AWS results are evidence, not support, until
[decision 18](kickoff-decisions.md#decisions-at-a-glance) says otherwise.

## 5. CI on AWS

CI repeats runs step 4 has proven.

### Transport canary

The base run per trusted PR, checks 2 to 4 in a periodic, on `main` first; which customer gateway
topology it repeats is its owner's call. PR runs need Test Platform
to accept PR code holding the account's credentials, at
[revisions approved outside PR code](ci-bootstrap-spec.md#credential-boundary).

### Full-stack qualification

Check 6 as a periodic, with the on-premises side emulated on EC2 as the VPN plan
[proposes](site-to-site-vpn-plan.md) and 7708 needs: the only automated path to a pod across AWS.

Both need one
[Test Platform request](https://github.com/openshift/evpn-gateway-appliance/pull/42#discussion_r4616321409)
under [decision 11](kickoff-decisions.md#decisions-at-a-glance): a funded account used only by these lanes (VPN readback returns pre-shared keys),
a restricted cluster profile, cleanup that survives cancellation and a budget alarm.

## Open questions

Proposals until [kickoff-decisions.md](kickoff-decisions.md#decisions-at-a-glance) records an
owner, date and link.

| Question | Proposal | Decides |
| --- | --- | --- |
| 7508 and 7513 require isolation; the appliance routes between stretches today. How does the product block it? | Block forwarding between stretch subnets | 7498 owner, Architecture |
| NAT traversal in emulation and the AWS runs: the VPN plan says none, but an appliance on EC2 sits behind one-to-one NAT | An emulated NAT hop in `ipsec`; the AWS runs use the elastic IP | 7500 and 7708 owner |
| Who owns the canary? [Decision 20](kickoff-decisions.md#decisions-at-a-glance) puts it outside 7500 | A story under 7498 with one named engineer | 7498 owner |
| FRR restart loss shows on FRR 10.6.2 but stays within the bound on the pinned 10.4.3, so the restart check cannot fail there | Run it on the FRR version the appliance will ship | 7505 owner |
| 7695 asks for a lane independent of containerlab; the merged `kind` check (#26) still uses containerlab | Owner to decide how the criterion is met | 7695 assignee |

[arp-suppression]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/arp-suppression
[aws-frr-fixture]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/aws-frr-fixture
[budget-frames]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/budget-frames
[config-changes]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/config-changes
[emulated-teardown]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/emulated-teardown
[frr-restart-loss]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/frr-restart-loss
[health-negative]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/health-negative
[ipsec-rerun]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/ipsec-rerun
[kind-day2]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/kind-day2
[kind-host-pod]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/kind-host-pod
[kind-pod-traffic]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/kind-pod-traffic
[kind-recreate]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/kind-recreate
[l2-control-frames]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/l2-control-frames
[l2-isolation]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/l2-isolation
[mac-move]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/mac-move
[monitoring]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/monitoring
[pr-dx-ipsec]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/pr-dx-ipsec
[pr-multihoming]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/pr-multihoming
[prefix-limit]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/prefix-limit
[required-results]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/required-results
[shared-asn]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/shared-asn
[tighten-routes]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/tighten-routes
[vpn-offline]: https://github.com/dfarrell07/evpn-gateway-appliance/tree/e2e/vpn-offline
