# EVPN Appliance Bootc Image

Part of [openshift/evpn-gateway-appliance](https://github.com/openshift/evpn-gateway-appliance).

The image embeds FRR and node-exporter. It does not install the frr RPM.

## Local smoke build (optional)

One `Containerfile`. `ARG BOOTC_BASE` defaults to `registry.redhat.io/rhel10/rhel-bootc`.

`frr-metrics.service` needs an FRR payload whose `frr-metrics` has `--disable-metrics-auth`
(openshift/frr#149). The default `FRR_IMAGE`, a 4.22 `frr-rhel9`, predates it, so every build below
sets `FRR_IMAGE` to a digest-pinned build that has it, from openshift/frr release-5.1 or later.
`image/tools/smoke-payloads.py` checks for the flag.

Release build, from the repository root. Auth defaults to `$HOME/.docker/config.json`.

```bash
make appliance-image FRR_IMAGE=<frr image>@sha256:<digest>
```

CI build. The base is `bootcImageCi` in `streams.yaml`.

```bash
make appliance-image \
  APPLIANCE_TAG=localhost/evpn-appliance-rhel10:ci \
  BOOTC_BASE=quay.io/centos-bootc/centos-bootc:stream10 \
  FRR_IMAGE=<frr image>@sha256:<digest>
```

The release build pulls the RHEL bootc base and the node-exporter payload from `registry.redhat.io`. The CentOS base still pulls the node-exporter payload from `registry.redhat.io`.

From the repository root, `make nested-ci-appliance-image` builds `localhost/evpn-appliance-rhel10:ci` with the CentOS base, then layers the vfs drop-in on that tag.

```bash
make nested-ci-appliance-image FRR_IMAGE=<frr image>@sha256:<digest>
```

A build reuses cached layers; set `NO_CACHE=1` to rebuild every one. As an opt-in check that is not part of `make check`, `make appliance-frr-check` reads the FRR version from the payload's libfrr (`image/tools/payload-frr-version.py`) and fails unless it equals the version that `FRR_IMAGE` (or the Containerfile default) runs. It compares versions only; it does not prove the payload is that image. It checks `localhost/evpn-appliance-rhel10:nested-ci` unless `CHECK_IMAGE` names another image, and reads `FRR_IMAGE` with the same registry auth file as the build. It relies on libfrr carrying `FRRouting/X.Y.Z`, as the default 4.22 image (10.4.3) and later builds do.

```bash
make appliance-frr-check FRR_IMAGE=<frr image>@sha256:<digest>
```

The child image copies `storage.conf` to `/etc/containers/storage.conf.d/99-evpn-vfs.conf` so nested Podman uses vfs. The appliance image does not contain that file. The smoke does not mount it.

These are two programs. They both ask whether the embedded FRR and node-exporter images run. They start those images in different places, so they do not share a runner.

On a machine that can boot systemd inside Podman, build the vfs child and run the boot smoke.

```bash
make nested-ci-appliance-image FRR_IMAGE=<frr image>@sha256:<digest>
python3 image/tools/smoke-nested.py localhost/evpn-appliance-rhel10:nested-ci
```

Success is this line.

```text
nested offline smoke passed for localhost/evpn-appliance-rhel10:nested-ci (this does not qualify bootc install, upgrade, rollback, or VM boot)
```

In nested Podman CI, systemd cannot mount sysfs. Build the appliance tag and run the payload smoke. Set `ARTIFACT_DIR` to a writable directory. That script does not use the vfs child.

```bash
make ci-appliance-image FRR_IMAGE=<frr image>@sha256:<digest>
ARTIFACT_DIR=/tmp/ega-artifacts python3 image/tools/smoke-payloads.py localhost/evpn-appliance-rhel10:ci
```

Success is this line.

```text
rootless payload smoke passed for localhost/evpn-appliance-rhel10:ci
```
