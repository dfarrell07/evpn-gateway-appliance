# Emulated EVPN end-to-end lane (CORENET-7508)

This lane deploys the on-prem appliance, relay and an emulated workload as a three-AS BGP
EVPN fabric and validates control-plane and data-plane behavior, using the collection's
own `playbooks/deploy.yml` as the thing under test. It is the simulated-topology gate
(L7) described in `plans/context/evpn-aws/pipeline-spec.md` and `ci-bootstrap-spec.md`.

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

Each scenario defines its topology, inventory and ordered playbook sequence. Scenarios
run sequentially with separate work/artifact subdirectories and containerlab names
(`ega-<scenario>`). A failed scenario is cleaned up in `full` mode; later scenarios still
run, and the lane fails if any scenario fails. Both runners forward `EGA_SCENARIOS` and
`EGA_STAGE`; scenario iteration and topology selection stay inside the entrypoint.
`deploy` and `destroy` require exactly one explicitly selected scenario; discovery and
multi-scenario runs must use the default `full` lifecycle.

## CORENET-7502 coverage boundary

The `multihoming` scenario runs the collection's normal deploy playbook for
both appliances and both relays, discovers the kind workload VTEPs, then runs the multihoming
assertions. Run both scenarios in the shared lane with:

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
this avoids requiring the SVD-only NetworkManager/nmstate attributes. VLANs 100, 200,
and 300 are trunked across it.

The lane checks the following behavior.

- both edge links in one LACP aggregator and a shared Ethernet Segment with a common
  anycast gateway IP/MAC;
- live BFD between each appliance and the relay, and receipt of peer Type-1 and Type-4
  routes over eBGP through that relay;
- DF election with equal preferences and takeover after the access link alone
  goes down. Appliance A keeps its BGP and BFD sessions with the relay and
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

The test stops FRR on each relay in turn while the underlay continues forwarding.
It waits for both appliances and all workload speakers to converge through the
surviving relay, which must receive EVPN prefixes from all of them. It then
requires five successful pings in each direction between the edge and a pod on
the VLAN 100 stretch. FRR is restored and its EVPN prefixes must return before
the next outage. The scenario also runs the appliance and access-link failure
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
      ipsec/              multihoming pair, shared multihoming/ group_vars plus IPsec host_vars
