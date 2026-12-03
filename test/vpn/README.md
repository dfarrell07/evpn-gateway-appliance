# Offline VPN tests

`run.py` calls product VPN tasks through the test collection's
`evpn_aws_vpn_sim/tasks/offline.yml` and a thin playbook. It shares the fake AWS
CLI and isolated environment in `test/aws_fake.py` with the Direct Connect tests.
A loopback EC2 endpoint answers the real `amazon.aws` modules, with EC2-shaped
errors and deletions that take a poll to finish; AWS credentials
are synthetic, credential files and instance metadata disabled.

Run from the repository root with Ansible, its collection dependencies and
`boto3`/`botocore` installed (also included in `make check` in the CI image):

```bash
make check-ansible-vpn USE_IMAGE=0
```

Success prints these eight checks and `0 of 8 cases failed` with elapsed time:

```text
ok   VPN task rerun reuses an orphan customer gateway; an existing VPN blocks rerun
ok   readback rejects a changed pinned option on the second tunnel
ok   readback rejects an omitted pinned option
ok   handoff refuses a pending VPN
ok   handoff carries both PSKs without printing them
ok   customer-gateway delete retries throttling and IncorrectState after VPN deletion; foreign resources survive
ok   VPN teardown reports UnauthorizedOperation without printing PSKs
ok   two appliances each get their own customer gateway, VPN and handoff; teardown removes both
```

Every play checks that no PSK appears in stdout or stderr. The successful
handoff checks both keys in memory under `no_log`. Teardown includes the product's
two 10-second customer-gateway retry delays. The two-appliance case runs the
product's per-appliance loop from an `onprem_appliances` inventory, which the
`ipsec` lab skips by injecting a fixture handoff.

This cannot prove live AWS timing, interoperability or data-plane behavior, or
full provisioning reruns. The existing lab regression runs once on a rootful host:

```bash
sudo EGA_SCENARIOS=ipsec test/e2e/run.sh
```

It must pass the tunnel, BGP, health and teardown checks without printing PSKs.
