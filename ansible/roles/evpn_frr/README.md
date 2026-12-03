# evpn_frr

Shared FRR configuration for the appliance, cloud relay, and workload VTEP.
Hosts require the appliance's `frr-container.service` and embedded FRR image
with `frr-reload.py`.

The calling role supplies its template. On a fresh host the role seeds a minimal
startup file so FRR can start. It renders the desired configuration separately
and uses the same validation and apply steps on every deployment.

Every deploy runs `frr-reload.py --test` followed by `--reload` without
`--overwrite`, using `--confdir /etc/frr/desired` to suppress FRR's implicit save.
FRR computes the live delta; only after a successful reload does Ansible copy
the desired file to `/etc/frr/frr.conf`, preserving its route-target import order.
VTEP templates put any explicit import equal to FRR's auto RT last, so both
imports survive startup. The auto RT is `<local AS modulo 65536>:<VNI>`;
if neither import matches, the templates keep their stable workload/on-prem order.
The startup file uses the container's FRR UID/GID, mode `0644`, and the full
private SELinux context of the `/etc/frr` bind mount (including MCS categories).
On unlabeled hosts, the label probe's `?` result is accepted and SELinux
attributes are omitted; other probe failures abort the deploy.
A redeploy retries an earlier failure even if the candidate file is unchanged.
Reload errors fail the deploy and leave the previous startup file untouched.
Manual `write memory` re-saves FRR's printout order and re-arms the restart issue; redeploy instead.

The appliance starts Zebra with `--graceful_restart` and uses FRR's default
route cleanup timer. Configuration updates are applied live.
