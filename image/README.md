# EVPN Appliance Bootc Image

Part of [openshift/evpn-gateway-appliance](https://github.com/openshift/evpn-gateway-appliance).

The image embeds FRR and node-exporter. It does not install the frr RPM.

## Inventory checks

```bash
python3 image/tools/check-image-inventory.py
# After registry.redhat.io login:
python3 image/tools/resolve-payload-digests.py --write
```

## Local smoke build (optional)

One `Containerfile`. `ARG BOOTC_BASE` defaults to `registry.redhat.io/rhel10/rhel-bootc`.

Release build:

```bash
cd image/rhel10
podman build \
  --secret id=dockerconfig,src="${CONTAINER_AUTH_FILE:-$HOME/.docker/config.json}" \
  -t "localhost/evpn-appliance-rhel10:dev" \
  -f Containerfile .
```

CI build. The base is `bootcImageCi` in `streams.yaml`.

```bash
cd image/rhel10
podman build \
  --secret id=dockerconfig,src="${CONTAINER_AUTH_FILE:-$HOME/.docker/config.json}" \
  --build-arg BOOTC_BASE=quay.io/centos-bootc/centos-bootc:stream10 \
  -t "localhost/evpn-appliance-rhel10:ci" \
  -f Containerfile .
```

The release build pulls the RHEL bootc base and both payload images from `registry.redhat.io`. The CentOS base still pulls both payload images from `registry.redhat.io`.

After the build, run this command from the repository root.

```bash
image/tools/smoke-nested.sh localhost/evpn-appliance-rhel10:ci
```

The smoke mounts image/rhel10/storage.conf as the main storage configuration and
over the base's vendor drop-ins, so nested Podman uses a plain VFS store; it fails
if any store option is inherited. The image does not contain that file.

The smoke disables the container network, starts the payload loader, FRR and
node-exporter, checks the fixture's local AS and router ID with `vtysh`, checks
node-exporter metrics on localhost without proxies, records the payload binaries,
and repeats the service checks after a restart. With `ARTIFACT_DIR` set, it saves
selected container state, unit status and journal, the nested store and Podman
version, nested containers, the boot log and the container removal output to
`runtime.txt`.

Success is this line.

```text
nested offline smoke passed for localhost/evpn-appliance-rhel10:ci (this does not qualify bootc install, upgrade, rollback, or VM boot)
```

## Run the build and runtime check

`image/tools/test-runtime.sh` pulls the bootc base, builds `image/rhel10/Containerfile`
from it and runs the nested smoke. Run it from a clean checkout on a disposable
rootful Podman host with cgroup v2 and enough disk space for the base and payloads:

```bash
runtime_artifacts=$(mktemp -d /var/tmp/ega-runtime-artifacts.XXXXXXXX)
sudo env SOURCE_REVISION="$(git rev-parse HEAD)" \
  REGISTRY_AUTH_FILE=/path/outside/repository/auth.json \
  ARTIFACT_DIR="$runtime_artifacts" \
  timeout --kill-after=3m 45m bash image/tools/test-runtime.sh
```

Use a new or empty artifact directory for each run. The runner rejects existing
entries before writing output, preserving earlier evidence and preventing old
image IDs or smoke logs from being attributed to a new source revision.

Keep registry auth outside `image/` and `ARTIFACT_DIR`; the build sees it only as
the `dockerconfig` secret. `BOOTC_BASE`, `FRR_IMAGE` and `NODE_EXPORTER_IMAGE` are
optional overrides; an unset `BOOTC_BASE` uses the Containerfile default. The caller
supplies one deadline for the complete run so cancellation reaches the build and
smoke together. The build skips layer caching and starts from this run's tag of the
pulled base, and the check removes its image and tag, preserving the original
failure if cleanup also fails. An interrupted build's Buildah working container
holds a copy of the registry secret, so the check removes it; a forced kill can
leave one, so tear down the disposable host after the check. Pulled base images
remain.

`ARTIFACT_DIR` receives `source-revision.txt`, `host-podman.txt` (the host's
cgroup version, rootless mode and Podman version), `base-pull.log`,
`base-image.txt` (the requested base, its image ID and digest),
`appliance-image.id`, `appliance-build.log`, `smoke.log`, `image-cleanup.log` and
the smoke's `smoke/runtime.txt`. The artifacts contain no registry auth file. A
proposed on-demand AWS VM Prow job provisions a RHEL VM, transfers a Git archive of
its tested commit and supplies these inputs; its configuration lives in
`openshift/release`. This check does not qualify a RHEL appliance disk or network
e2e topology.
