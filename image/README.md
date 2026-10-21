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

The smoke mounts image/rhel10/storage.conf so nested Podman uses the vfs driver. The image does not contain that file.

Success is this line.

```text
nested offline smoke passed for localhost/evpn-appliance-rhel10:ci (this does not qualify bootc install, upgrade, rollback, or VM boot)
```

