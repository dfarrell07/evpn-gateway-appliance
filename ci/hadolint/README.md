# Dockerfile lint

`make check-dockerfiles` runs Hadolint 2.15.1, installed in `Dockerfile.ci`
through `hadolint-py==2.15.1.2`. <!-- public-safe: ok -->
To use the pinned tool on the host, activate a Python virtual environment first:

```bash
python3 -m pip install hadolint-py==2.15.1.2  # public-safe: ok
make check-dockerfiles USE_IMAGE=0
```

The target selects tracked and new unignored `Dockerfile*` and `Containerfile*`
files at any depth. Unused `Dockerfile.root` is excluded pending its removal in
PR #13. New image sources must satisfy the same check when they arrive.

The required root `.hadolint.yaml` keeps the native defaults. The target clears
its child environment, sets the output format and uses the native `info`
failure threshold. Host no-fail, ignore, severity and format settings cannot
weaken it. Put reviewed exceptions beside the affected instruction with a reason;
the CI base and OS-package exceptions do not apply to product Containerfiles.

Hadolint can fall back to defaults after malformed configuration. The shared
`verify` gate's YAML check rejects malformed YAML; a missing config fails the
Hadolint target itself.
