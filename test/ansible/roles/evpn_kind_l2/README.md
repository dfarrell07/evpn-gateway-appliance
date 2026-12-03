# evpn_kind_l2

Check CORENET-7508 point 4 after `evpn_kind_routes` in the same play. For each
VNI, wait for ICMP convergence between the named pod and its `vm-<stretch>`,
then require a fresh three-packet sample with zero loss in both directions.
The measurement is never retried to hide loss. A Python standard-library UDP
client in the simulated host sends a random nonce to agnhost's UDP echo server
and requires the identical response within three seconds. The pod is ready
once agnhost answers HTTP on `/healthz`; the measured exchange is never retried.

Uses ping in both images, Python already on the appliance, and the preloaded
agnhost image. Requires the nonempty appliance group and probe facts gathered
by `evpn_kind_routes`. The last failed probe is printed before failing the play.
