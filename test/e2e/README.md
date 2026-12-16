# Emulated EVPN end-to-end lane (CORENET-7508)

This lane deploys the on-prem appliance, relay and an emulated workload as a three-AS BGP
EVPN fabric and validates control-plane and data-plane behavior, using the collection's
own `playbooks/deploy.yml` as the thing under test. It is the simulated-topology gate
(L7) described in `plans/context/evpn-aws/pipeline-spec.md` and `ci-bootstrap-spec.md`.

The emulated, IPsec and multihoming scenarios end with the product teardown, then check that the appliance and relay keep
no WireGuard tunnel and that their FRR is back to its empty configuration (no BGP, blackhole routes, `EGA-` prefix lists, VNIs or `evpn mh` settings, in the running configuration or in the saved `/etc/frr/frr.conf` that FRR loads on restart), and that the appliance keeps none of
the role's interfaces, NetworkManager profiles, policy rules or files.

This directory is the **CI lane harness** (despite the `e2e` name): it also hosts the molecule
lane, which reuses the same rootful-target machinery. Both lanes share one core, `run_remote.sh`,
and differ only in the in-container script it runs (`EGA_ENTRYPOINT`).

Entry points, by how they are meant to be run:

- `test/e2e/run.sh` — run **locally, on a rootful host**, with the images already present.
- `test/e2e/run_remote.sh` — the **shared CI core**: from an unprivileged local checkout it builds
  and runs a lane on a target over SSH (and, with no target, locally for convenience). Called
  directly it runs the e2e lane (backward compatible); the named wrappers below just set the lane.
- `test/e2e/run_e2e.sh` / `test/e2e/run_molecule.sh` — thin wrappers over `run_remote.sh` selecting
  the e2e or molecule lane. A Prow status then reads `e2e` / `molecule`. The molecule wrapper also
  skips the EE build (molecule drives the role with the CI image's own ansible, not the shipped EE).

All are runner-agnostic — the same scripts work under a Prow test step or a GitHub Actions
VM; the runner only provides env and collects artifacts.

The e2e entrypoint discovers all `scenarios/*.env` definitions by default, in filename
order. Set `EGA_SCENARIOS` to comma-separated names to select scenarios and their order
(a single name selects just that scenario):

```bash
sudo EGA_SCENARIOS=emulated test/e2e/run.sh
```

Each scenario defines its topology, inventory and ordered playbooks, and may list
`required_groups` (default `onprem_appliances`). Before deploying the lab, the runner
requires at least one host in each of those groups. A play that names an unknown group or host fails the
playbook. A play for a declared empty group still skips quietly, and so does a task skipped
by `when:`. Each scenario lists its required invocations in order as
`playbook=marker[,marker...]` entries in `required_results`. Each invocation must
print its own `EGA_RESULT=<marker>` lines in a `full` run. A scenario
that runs your own `EGA_PLAYBOOKS` in place of its default skips this (`run.sh` passes the variable
through, checked to be space-separated playbook names; `run_remote.sh` does not); `multihoming` ignores the
variable, so its results are still required.
Scenarios run sequentially with separate work/artifact subdirectories and containerlab names
(`ega-<scenario>`). A failed scenario is cleaned up in `full` mode; later scenarios still
run, and the lane fails if any scenario fails. Both runners forward `EGA_SCENARIOS` and
`EGA_STAGE`; scenario iteration and topology selection stay inside the entrypoint.
`deploy` and `destroy` require exactly one explicitly selected scenario; discovery and
multi-scenario runs must use the default `full` lifecycle.

## CORENET-7502 coverage boundary

The `multihoming` scenario runs the collection's normal deploy playbook for
both appliances and both relays, discovers the kind workload VTEPs, then runs the multihoming
assertions. It then tears down, checks the teardown, deploys again (the deploy's own
health check checks BGP and the local Ethernet Segment, not the Type-4 routes or the designated-forwarder role) and tears down once more. Run both scenarios in the shared lane with:

```bash
EGA_SCENARIOS=emulated,multihoming test/e2e/run_remote.sh
```

For image exports on a host with a small `/tmp`, set `TMPDIR=/var/tmp` before
invoking the remote runner.

The CI topology emulates the upstream DVS/edge segment with a VLAN-aware Linux bridge
and a VLAN trunk. The edge side terminates one 802.3ad bond with one member toward each
appliance; each appliance contributes one link through its own single-member 802.3ad
bond. This follows the FRR EVPN-MH test topology and models the shared edge actor without
pretending that a plain Linux bridge implements vendor-specific MLAG.
Both appliances run FRR EVPN-MH with the same numeric discriminator and system MAC,
which produces the shared Type-3 ESI. Both appliance modes use one fixed-VNI VXLAN
device per stretch, attached to the shared bridge as an access port;
this avoids requiring the SVD-only NetworkManager/nmstate attributes. The kind workload
uses the production stretch (VLAN 100, VNI 10100).

The lane checks the following behavior.

- both edge links in one LACP aggregator and a shared Ethernet Segment with a common
  anycast gateway IP/MAC;
- live BFD between each appliance and both relays, and receipt of peer Type-1 and Type-4
  routes over eBGP through the relays;
- DF election with equal preferences and takeover after the access link alone
  goes down. Appliance A keeps its BGP and BFD sessions with both relays and
  withdraws its Type-1 Ethernet A-D per-ES route, leaving appliance B as the
  sole active EVPN next hop for the edge MAC;
- DF takeover after the appliance uplink goes down, FRR requests access
  protodown, and the test then disconnects the access link and stops FRR;
- the surviving appliance's Type-2 advertisement for the edge-host MAC and
  zero-loss VXLAN traffic initiated from each side after convergence;
- recovery after both link failures and an abrupt FRR container restart. The
  edge LACP bundle regains both members, the workload receives the restored
  appliance's Type-2 route for the edge MAC, and both VTEPs become active next hops.

The outage test leaves the management link up for restoration. The lab veth
does not enforce protodown, so the test checks FRR's request before bringing
the access link down explicitly. Access-link withdrawal on production NICs,
physical power loss, cable pulls, and NSX/DVS behavior need separate validation.
Flood suppression on a supported FRR payload is also a separate qualification
step. [Upstream FRR split-horizon work](https://github.com/FRRouting/frr/pull/23741)

The scenario uses distinct appliance ASNs and two relays. The earlier appliance plan proposed a shared ASN with direct iBGP or
`allowas-in`. With unique ASNs, the relays preserve the original VTEP next hops and
neither appliance needs a direct peer session or relaxed AS-path loop checks.

## CORENET-7503 end-to-end HA

The `multihoming` scenario connects a multihomed pair of appliances and a shared LACP
edge to two EVPN relays. The relays reach OVN-Kubernetes and FRR-K8s through the
emulated transit gateway. The production playbook discovers the workload VTEPs
from Kubernetes and checks the sessions to both relays before the outage test.

The transit gateway carries VXLAN directly between the appliances and kind VTEPs.
The test disconnects each relay's fabric link in turn and checks that BFD detects
the outage on both appliances and every kind speaker. Each appliance must retain
the other's Type-1 and Type-4 routes through the surviving relay, and the probe's kind speaker must
retain both appliance next hops. The test requires zero packet loss in each
direction between the edge and the production pod after convergence. It restores
the relay's link and waits for its EVPN prefixes to return before the next outage. The scenario also runs the appliance and access-link failure
checks described above. The separate `kind` scenario remains the single-appliance
WireGuard baseline with a real workload.

```bash
sudo EGA_SCENARIOS=multihoming test/e2e/run.sh
```

## Layout

```text
test/
  ansible/                test-only collection (network.evpn_gateway_test): on-prem and AWS VPN sim roles + playbooks; installed into the EE
  e2e/
    run.sh                run a lane locally (rootful): podman run the toolchain image, run ${EGA_ENTRYPOINT}
    run_remote.sh         shared core: against a remote target (or locally): export, ship, build, run
    run_e2e.sh            wrapper: select the e2e lane (entrypoint_e2e.sh)
    run_molecule.sh       wrapper: select the molecule lane (entrypoint_molecule.sh; skips the EE build)
    entrypoint_e2e.sh     iterate scenarios: clab deploy -> scenario playbooks -> teardown
    entrypoint_molecule.sh  molecule in-container steps: test selected scenarios
    topology/
      emulated.clab.yml   the emulated fabric
      kind.clab.yml       single-appliance WireGuard with a kind workload
      multihoming.clab.yml multihomed appliances and dual relays with a kind workload
      ipsec.clab.yml      the IPsec variant (TGW as the AWS VPN endpoint)
    inventory/
      emulated/           e2e Ansible inventory + group_vars for the emulated fabric
      kind/               inventory for the single-appliance kind scenario
      multihoming/        inventory for the combined HA scenario
      ipsec/              multihoming pair over IPsec, with its own stretches and VPN host_vars
    scenarios/            *.env definitions: topology, inventory, ordered playbooks
    kind/                 kind scenario assets: cluster config, setup-cluster.sh, manifests
    ee/                   execution-environment definition + build.sh (make ee-image)

ansible/
  extensions/molecule/    molecule scenarios (collection-mode; run by the molecule lane)
    config.yml            shared driver/provisioner/test_sequence; scenarios inherit it
    evpn_onprem_appliance/           per-role dir
      nm_networking/                 per-task group -> scenario names like evpn_onprem_appliance/nm_networking/default
        resources/        shared create/destroy/prepare/converge/present_environment + deploy_vars/modify_vars
        default/          converge + ownership-reconcile + reboot
        modify/           re-converge a changed config (add/remove stretch, SVI edit)
        teardown/         converge then teardown, assert empty
      validation/         controller-only input validation
    evpn_cloud_infra/
      validation/         controller-only input validation
    deploy/
      validation/         controller-only preflight checks
    resources/validation/ shared input-contract test tasks
```

## run.sh — local, rootful

### Execution model

Everything runs on a host with a real kernel (veth, netns, VXLAN, netfilter), under rootful
podman. The CI image (`Dockerfile.ci`) carries the toolchain — containerlab, Ansible,
pytest, testinfra — so the same image runs the static checks and this lane, the host
installs nothing, and tool versions are pinned in one place. containerlab runs from that
image against the host's podman socket, so the node containers are siblings on the host
runtime and get the host kernel. The `ipsec` and `multihoming` scenarios need one that installs
FRR's FDB next-hop entry for a MAC behind two appliances. RHEL 10 does; Fedora's 7.2.11 does not, so
unicast floods to both appliances and the ping checks fail on duplicate replies.

`deploy.yml` itself runs from an **execution environment** (`test/e2e/ee/`, built by
`make ee-image`) — the same artifact AAP runs, built from the collection's own EE metadata
so its runtime deps (`wireguard-tools`, `netaddr`, `boto3`) are derived, not hand-pinned.
The toolchain launches it as a sibling container on the host runtime; the toolchain itself
only drives containerlab and (later) the assertions.

`run.sh` expects the CI, EE and appliance node images to be present already; it sets no env
of its own and builds nothing. `run_remote.sh` is what builds and stages those images (below).

### Contract

- `EGA_E2E_IMAGE` — the CI image (`Dockerfile.ci`), which also carries the e2e tools
  (default `localhost/evpn-gateway-appliance-ci:local`, `make`'s tag).
- `EGA_NODE_IMAGE` — node image containerlab instantiates: the appliance `nested-ci` image
  (vfs storage baked in; `make nested-ci-appliance-image`). Default
  `localhost/evpn-appliance-rhel10:nested-ci`; CI overrides with a digest.
- `EGA_EE_IMAGE` — execution environment that runs `deploy.yml` (`make ee-image`; default
  `localhost/evpn-gateway-appliance-ee:local`). Must be in the same (rootful) store the lane uses.
- `EGA_WORK_DIR` — host dir for the lab working files (the clab lab dir, the ephemeral SSH
  keypair, the staged inventory), mounted at the same path on host and in-container so the
  sibling node/EE containers can bind from it (default `/tmp/ega/work`).
- `EGA_ARTIFACT_DIR` — a failed scenario writes `<scenario>/<node>.log`
  before teardown, best-effort, with
  FRR version and state, the FRR crash log (read from the FRR container that exists then, which may have
  replaced the one that failed), kernel networking state, WireGuard status, IPsec
  policy and counters, and up to
  150 journal lines each for frr-container, frr-metrics and ipsec. Kind also writes
  `frr-k8s.log` with up to 150 lines per FRR pod. The playbook output and these logs pass
  through `redact_secrets.sh`, which replaces lines with a test pre-shared key or a private key by
  `EGA_SECRET_REDACTED` before they are printed or written, and the scenario fails when that
  marker, or a raw key, is in `ansible.log` or the artifacts. A direct `run.sh` defaults to
  `$ARTIFACTS/ega-e2e`, then `/tmp/ega/artifact`; `run_remote.sh` sets it to its lane's artifact directory.
- `EGA_SCENARIOS` — comma-separated scenario names, e.g. `emulated,other`; defaults to all
  `scenarios/*.env` definitions. A single name is supported through the same interface.
- `EGA_STAGE` — `full` (deploy + validate + tear down), `deploy` (same but leave the lab up
  for inspection), or `destroy` (tear down a lab left up by `deploy`). Default `full`.
  `deploy` and `destroy` require `EGA_SCENARIOS` to name exactly one scenario explicitly,
  even if discovery would find only one definition. Other combinations fail before any lab changes.
- `EGA_REPEAT` — run each scenario's playbook sequence this many times in the same lab
  (an integer from 1 to 999, default 1, `full` only). The `emulated` sequence ends in teardown
  and its checks, so `EGA_REPEAT=5` deploys and tears down five times; each pass must report
  every required result from its listed invocation. A sequence that does not end in
  `teardown_check` (such as `kind`'s) rejects a repeat, and so does any other invalid value:
  every selected scenario is checked first, so the run exits 2 before any scenario starts.
  `run.sh` and `run_remote.sh` pass it through; `run_remote.sh` validates it before it ships anything.
- `EGA_E2E_SRC` — bind a repo checkout over the image's baked `/src` for live dev (default
  unset → use the baked `/src`; the image is the artifact under test in CI).
- `EGA_RUNTIME_SOCK` — host podman socket (default `/run/podman/podman.sock`).

`EGA_E2E_IMAGE`, `EGA_NODE_IMAGE` and `EGA_EE_IMAGE` default to the tags `make` stamps on
locally-built images (`make ci-image` / `ee-image` / `nested-ci-appliance-image`), so once
you've built them locally you can run `run.sh` without setting any of those three. CI, where the
images are registry pullspecs/digests, sets them explicitly.

### Usage

The clab node image is the appliance `nested-ci` image (vfs baked in); build it with
`make nested-ci-appliance-image`, which builds the `:ci` parent (CentOS CI base + FRR/node-exporter,
pulled with your registry pull secret) and layers the vfs drop-in. Everything is rootful, so
build into the rootful store and run under `sudo`:

```bash
sudo make ci-image          # localhost/evpn-gateway-appliance-ci:local (Dockerfile.ci)
sudo make ee-image          # localhost/evpn-gateway-appliance-ee:local (the EE that runs deploy.yml)
sudo make nested-ci-appliance-image CONTAINER_AUTH_FILE="$HOME/.docker/config.json" \
    FRR_IMAGE=<frr image>@sha256:<digest>   # the clab node image; FRR with --disable-metrics-auth
sudo test/e2e/run.sh
```

The images above use the default tags, so no image env is needed; override any of
`EGA_E2E_IMAGE` / `EGA_NODE_IMAGE` / `EGA_EE_IMAGE` to point elsewhere.

The toolchain image bakes the repo (`COPY . /src` in `Dockerfile.ci`), so by default the lane
runs exactly what the image carries. For a faster dev loop, set `EGA_E2E_SRC="$PWD"` to bind
your live checkout over the baked `/src` and pick up harness edits (`test/e2e/` — topology,
inventory, `entrypoint.sh`, tests) without rebuilding the toolchain image (`sudo
EGA_E2E_SRC="$PWD" test/e2e/run.sh`). It does **not** affect the collection: `deploy.yml` runs
from `EGA_EE_IMAGE`, so collection edits need `make ee-image`.

Explicitly select one scenario to leave its lab up for inspection with `EGA_STAGE=deploy`,
then tear down that same scenario with `EGA_STAGE=destroy`:

```bash
sudo EGA_SCENARIOS=emulated EGA_STAGE=deploy test/e2e/run.sh
sudo EGA_SCENARIOS=emulated EGA_STAGE=destroy test/e2e/run.sh
```

Each kind-topology scenario's `ega-<scenario>` name is reserved to this lane on
the shared runtime and names both the kind cluster and its podman network — do not
use it for another cluster or network: `destroy` removes both by their exact names,
running or stopped, whatever the work dir's kubeconfig and API state are.

## Transport scenarios

`emulated` runs the WireGuard transport and `ipsec` the IPsec one. The `ipsec` inventory
reuses the physical trunk settings and defines its own stretches and VPN settings.
Its two appliances have ASNs 65044/65045 and VTEPs 10.44.44.1/10.44.44.5, advertising independent /32s
inside the shared 10.44.44.0/24. They share ESI `03:02:65:67:61:00:01:00:00:01`, anycast gateways and
a bonded edge host with one LACP member per appliance. The shared simulator creates one set of VM
namespaces on that edge, .11 in each stretch; the topology's edge SVI keeps .10. The relay (65100)
peers with both ASNs and preserves next hops; the workload (65200) imports both appliance ASNs.
Each appliance has its own VPN connection (two tunnels, public test-only handoffs in `host_vars`).
The TGW runs Libreswan responders and FRR for all four tunnels, with separate infra/workload VPC links.
The customer underlay routes between appliance VTEPs through the lab management network; AWS traffic
crosses IPsec. After checking LACP and segment recovery, the lab deletes the TGW responder carrying
appliance A's relay traffic. Once both directions use the surviving tunnel, every ping from A's VTEP to
the relay and workload must succeed, FRR must report no protodown reason, and the relay's EVPN session
with A must not have dropped since before the fault. Cleanup restores the TGW responder and brings up A's
connection if the fault check failed. On success, A must reconnect on its own. A second case then drops
IKE (UDP 500 and 4500) and ESP to and from one AWS endpoint on A, with no delete: the other tunnel must carry
numbered echoes in both directions, lost only within the BGP hold time plus two IKE `dpddelay`s plus
`retransmit-timeout`, read from the deployed configuration (90 s as deployed; these timers run concurrently, so the
sum is a ceiling, not a measurement), and removing the drop must bring back both Child SAs and BGP sessions. Once both
underlay BGP sessions recover, the checks delete the other responder and repeat the probe through the restored tunnel
alone. The workload must still see both appliances as active next hops before the checks delete the last
responder. They require FRR's tunnel-triggered access protodown request with Ethernet links still up,
then disconnect A's access link because the lab veth does not enforce protodown. They reuse the
multihoming checks for convergence to appliance B and zero-loss traffic initiated from each side after
convergence. Cleanup restores the access link and connections in `always`, followed by appliance and tunnel
recovery checks; every wait is bounded. The lane does not prove IKE/ESP proposal compatibility with AWS (the simulator copies
the appliance's), AWS telemetry, NAT-T, rekey or maintenance behavior, ECMP, or route limits.
Numbered echoes from A's VTEP to the relay run through each single-tunnel cut; their losses must
span at most 10 s for the orderly delete. The product health check and the exact EVPN routes must pass after the faults.
Its Libreswan responder (`uniqueids=no`) can keep an older Child SA until it expires (an hour)
after a tunnel is replaced or torn down. It ends with the product teardown and a check that the appliance's
four VPC policy rules (checked after deploy), XFRM policies, states and interfaces are gone,
that a rerun retries a failed removal with Libreswan stopped,
that the removal leaves if_id 1 alone without the role's configuration, and that no FRR static routes remain. `EGA_STAGE=deploy` skips `*.teardown` and `*.teardown_check`
playbooks so the lab stays deployed for inspection.

`emulated` also restarts FRR on the appliance and then the relay under numbered traffic
(`frr_restart_loss`): the loss may span at most 20 s, forwarding must be back within 10 s of the restart returning and nothing may be lost in the 60 s after BGP is Established again. On the pinned FRR 10.4.3 a restart loses only 1 to 4 s when measured. This check has not been run on FRR 10.6.2, where full BGP graceful restart was seen losing traffic for minutes, with its last loss 300 s in: a loss that comes later than the 60 s window is not measured with this check.

`dx` runs the Direct Connect transport. Its inventory links the `emulated` inventory and
adds `group_vars/all/tunnel.yml`, and its playbooks rerun the read-only preflight after
the deploy, then run the appliance teardown and its check, which also requires the ARP sysctl file gone and
arp_announce back to its value before the deploy. The teardown restores the value the host's sysctl files set, so a
value set only at runtime before the deploy is not restored; the lab sets none. A
plain routed 8500-byte link from the appliance to the TGW node stands in for the customer
router, transit VIF and DX gateway, in `safe` MTU mode. It does not prove the AWS Direct
Connect checks, VIF BGP, MD5, route limits or failover.
With TGW eth3 at MTU 1549, small pings must pass and the relay's DF check must fail. At 1550 the relay's DF check must pass.
With the workload-facing TGW eth2 at MTU 1549, the appliance's DF check to the workload VTEP must fail, and at 1550 it must pass.
Numbered echoes from a VM to its cloud gateway run through the carrier loss; their losses must span
at most 180 s (the test's own 60 s hold, which times its checks and not a product timer, plus the 120 s recovery
limit), and the product health check must pass afterwards.
During carrier loss, route lookups for both VPCs must hit the kernel blackhole. After recovery the appliance must have an
Established EVPN session to the relay and ping both peers without loss. Teardown must remove both VPCs' FRR routes and policy rules.

The multihoming lane uses the DX shape: two VTEPs on dummy devices, distinct
transit /30 uplinks through the TGW router, and EVPN multihop peering to the
relay's private IP. Uplink discovery resolves each directly connected `tunnel.next_hop`;
FRR installs the VPC routes without a bootstrap route to the relay. NetworkManager configuration is
bind-mounted before startup; only eth2 is unmanaged on appliances so nmstate
can still manage the eth1 access trunk. AWS telemetry is disabled; this lane
does not qualify active-active forwarding over a real circuit (CORENET-7502).

## run_remote.sh — remote target (or local, no target)

### Execution model

`run_remote.sh` builds on `run.sh`: it just gets everything in place on the target and then
runs `run.sh` there. From an unprivileged local checkout it exports the base images to
tarballs, ships them over SSH, and on the target loads a local registry, builds the appliance
images (and, for the e2e lane only, the EE), and runs `run.sh`. The local side needs no root —
only the target does the rootful work. With no target (`SSH_REMOTE` unset) it does the same export/build/run on this
host, which is then the rootful one.

### Contract

- `SSH_REMOTE` — `user@host` of the target; unset runs everything on this host.
- `SSH_OPTS` — ssh/scp options, word-split (remote only), e.g.
  `-i /path/key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null`.
- `FRR_IMAGE`, `NODE_EXPORTER_IMAGE` — **required**: the appliance's embedded FRR / node-exporter
  payload (CI injects the in-cluster `metallb-frr` / `prometheus-node-exporter` pullspecs; pass
  them explicitly locally).
- `EE_BASE_IMAGE`, `APPLIANCE_BASE_IMAGE` — exported OS bases (default public CentOS Stream 10
  images; CI injects in-cluster pullspecs).
- `CI_IMAGE` — the CI image to ship (default
  `containers-storage:localhost/evpn-gateway-appliance-ci:local`, the local `make ci-image`
  build; CI passes a digest). A bare ref is a `docker://` pullspec; an explicit skopeo transport
  is honored.
- `REGISTRY_AUTH_FILE` — pull secret for the export, used only if present (default the local
  docker config).
- `ARTIFACTS` — local dir the lane's artifacts are collected into, in `ega-e2e` or `ega-molecule`
  (default `/tmp/ega/artifact`; Prow sets it). A remote lane writes to a per-run directory on the
  target, and only that run's artifacts replace the local directory (even on failure);
  `run.sh` makes the artifact dir world-readable on exit so the SSH user can collect it without
  `sudo`. A failed scenario's logs are at `$ARTIFACTS/ega-e2e/<scenario>/<node>.log`; they were
  at `$ARTIFACTS/<scenario>/` before the lane directory was added, so update any job that reads the old path.

### Usage

The one image it needs locally is the CI image (which carries the export tooling and bakes the
repo), so build it rootless and point the script at the target:

```bash
make ci-image               # localhost/evpn-gateway-appliance-ci:local, rootless
SSH_REMOTE=user@vm \
SSH_OPTS="-i /path/key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null" \
FRR_IMAGE=<ocp frr> NODE_EXPORTER_IMAGE=<ocp node-exporter> \
REGISTRY_AUTH_FILE="$HOME/.docker/config.json" \
test/e2e/run_remote.sh
```

The remote must be provisioned with `podman`, `skopeo` and `make`, `podman.socket` enabled, and
passwordless `sudo`; the script installs nothing on it.

For convenience and testing it can also run with **no target** (`SSH_REMOTE` unset), doing the
same export/build/run entirely on this host. That path is rootful, so build into the rootful
store and run under `sudo`:

```bash
sudo make ci-image
sudo env FRR_IMAGE=<ocp frr> NODE_EXPORTER_IMAGE=<ocp node-exporter> \
    REGISTRY_AUTH_FILE="$HOME/.docker/config.json" \
    test/e2e/run_remote.sh
```

### Against a local VM, without a registry

A VM on your own machine (any systemd distribution with `podman`, `skopeo` and passwordless `sudo`)
works as the target. An image reference with an explicit skopeo transport is passed through as given,
so images you already hold as `docker-archive` tarballs need no registry login:

```bash
I=docker-archive://$HOME/images
SSH_REMOTE=vm SSH_OPTS="-F $HOME/vm/ssh_config" \
TMPDIR=/var/tmp/ega ARTIFACTS=$PWD/artifacts EGA_SCENARIOS=multihoming \
FRR_IMAGE=$I/frr.tar NODE_EXPORTER_IMAGE=$I/node-exporter.tar \
EE_BASE_IMAGE=$I/ee-base.tar APPLIANCE_BASE_IMAGE=$I/appliance-base.tar \
CI_IMAGE=containers-storage:localhost/evpn-gateway-appliance-ci:local \
test/e2e/run_remote.sh
```

- `SSH_REMOTE` can be a host alias from the ssh config named in `SSH_OPTS`.
- The CI image bakes the checkout it was built from, so rebuild it (`make ci-image`) after changing
  the tree you want to test; the scenario files and roles under test come from that image.
- Select one scenario with `EGA_SCENARIOS` to keep a run short; the artifacts of a failed run are
  copied into `ARTIFACTS/ega-e2e` as for CI.
- Run one lane per VM at a time: scenarios use fixed containerlab names.

## IPsec lifecycle checks

After its health checks the `ipsec` scenario reruns the deploy, restarts IPsec on each appliance in turn and, at
teardown, checks that the host objects are gone. The checks and their bounds are in the headers of
`test/ansible/playbooks/ipsec_rerun.yml` and `ipsec_restart.yml`, and in `ipsec_host_objects.yml` for the
teardown. They add a second deploy and two restarts. Each restart waits up to 180 s for a Child SA on both AWS
connections and then up to 225 s for the appliance's Ethernet Segment.

## Molecule lane

The Molecule lane tests role behavior in isolation. The on-prem networking scenarios cover
idempotence, ownership reconciliation, teardown, and persistence across reboot. The FRR scenario
covers first startup, live configuration changes, unchanged redeploys, drift correction,
invalid configuration, and reload retries. The validation scenarios check appliance and relay
input contracts through both role entry points, including partial inventories and invalid values.
A separate deploy scenario checks preflight failure handling. All three run controller-only,
without provisioning targets.

`run_molecule.sh` reuses `run_remote.sh` and selects `entrypoint_molecule.sh`.

Because live networking needs a real kernel (vxlan/bridge netlink) and a privileged systemd container,
the lane cannot create its instance from the nested, rootless Prow container — same constraint as e2e.
The Molecule Podman driver runs the appliance image as a sibling container over the rootful
Podman socket mounted in the CI image. The networking scenarios check devices, SVI IPs,
self-VLANs, `neigh_suppress`, ownership, and teardown. The FRR scenario checks running and
saved configuration and verifies that configuration changes keep the same service invocation
and BGP process.

```bash
# Same invocation shape as e2e; the wrapper only selects the lane.
SSH_REMOTE=user@vm SSH_OPTS="..." \
FRR_IMAGE=<ocp frr> NODE_EXPORTER_IMAGE=<ocp node-exporter> \
test/e2e/run_molecule.sh
```

Scenarios live under `ansible/extensions/molecule/` (see the Layout above). Set `EGA_SCENARIOS`
to one nested path or a comma-separated list, for example
`EGA_SCENARIOS=evpn_onprem_appliance/nm_networking/default,evpn_onprem_appliance/nm_networking/modify`.
Unset or empty runs all scenarios. The Molecule lane does not use `EGA_STAGE`.

The `deploy/teardown` scenario deploys the on-prem appliance and relay, then
invokes the shipped teardown playbook twice. An inventory-only workload peer
supplies the relay's BGP input; no workload VTEP is deployed or torn down. It checks absent
WireGuard and deployment networking, preservation of unrelated resources, and a
minimal live/saved FRR configuration with stable service and BGP process identity.
The second teardown must leave this baseline unchanged and report only FRR's
mandatory live reconciliation as changed. Monitoring and fabric connectivity
qualification are outside this scenario.

## Status

Deploy + the collection's health check pass end to end: three-AS eBGP, Type-2/3 exchange,
and bidirectional L2 reachability across the fabric. Still to add: explicit pytest
assertions (Type-2/3, BUM, isolation) and the Prow/CI job wiring (cross-repo).

## Testing plan (not yet built)

**What goes where.** The production collection's `health_check.yml` playbook calls the
relay and appliance roles' `health_check` entry points (FRR running, BGP Established,
received EVPN prefixes on the relay, remote VTEPs per VNI on the appliance, and
WireGuard or IPsec state when selected); it ships and runs in AAP too. Workload-side and
simulated-host reachability checks stay in the test collection.
`pytest` (`test/e2e/tests/`) is the CI gate for
what shouldn't live in a shipped health check: negative/isolation tests, independent
verification (don't grade a deploy by replaying its own health check), harness-only probes
(tcpdump/scapy, MSS/MTU), and JUnit evidence mapped to the Jira criteria. pytest runs in the
toolchain (not the EE), against the live fabric, via testinfra's podman backend over the
mounted socket. A `conftest.py` reads the same inventory/`group_vars` the deploy used so
tests and deploy can't drift.

**Scenarios.** Some assertions need a different deploy config (internet vs direct underlay,
MSS on/off, isolation model). A scenario = base `group_vars/all.yml` + a thin overlay of
deltas (`scenarios/<name>.yml`, applied as extra-vars), plus a topology variant selected
by its `scenarios/<name>.env` definition. The same scenario file drives both the deploy
vars and the test expectations. A full deploy costs minutes, so tests are grouped by
scenario: deploy once per scenario, run its tests, tear down (fresh topology each time for
EVPN-state isolation).

**Orchestration.** CI calls `run.sh` once; the runner only sets env and collects artifacts.
`entrypoint_e2e.sh` calls `run_scenario` for every selected `scenarios/<name>.env`, with a
fresh deploy and cleanup per scenario in `full` mode. `EGA_SCENARIOS=emulated` narrows a run
for local iteration without a separate single-scenario interface. Add scenario definitions
as new assertions land; pytest fixtures and per-scenario JUnit evidence remain future work.

## Deferred (tracked, not covered yet)

- Internet-mode MTU enforcement and MSS clamping: the roles implement no nftables/MSS
  tasks today; the assertions land under CORENET-7514, which implements the clamp. This
  lane provides the internet-mode (WireGuard) topology hook.
- VNI isolation: the appliance currently routes between tenant subnets; the isolation
  test will be authored as `xfail` pending an isolation-model decision.
