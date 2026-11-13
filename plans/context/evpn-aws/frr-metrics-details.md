# FRR metrics details (CORENET-7504)

Evidence behind the [plan](frr-metrics-plan.md)'s claims, with pointers to the PRs that implement
it. The [2026-11-10 version of this file](https://github.com/openshift/evpn-gateway-appliance/blob/a7739d046379655fa628808ccb72d971cc0cc4c3/plans/context/evpn-aws/frr-metrics-details.md) keeps the full source
evidence that the sections below link to.

## Source baseline and repository boundaries

Merged EGA #6 (2026-10-23) embeds FRR and node-exporter; `frr-metrics.service` is
not installed ([revisions checked](https://github.com/openshift/evpn-gateway-appliance/blob/a7739d046379655fa628808ccb72d971cc0cc4c3/plans/context/evpn-aws/frr-metrics-details.md#source-baseline-and-repository-boundaries)).

## What the prototype's checks become

The prototype's relay check on EVPN `pfxRcd` maps to #528's per-family accepted-prefix gauge:
FRR uses the same count for summary `pfxRcd` and neighbor `acceptedPrefixCounter`
([FRR source](https://github.com/openshift/evpn-gateway-appliance/blob/a7739d046379655fa628808ccb72d971cc0cc4c3/plans/context/evpn-aws/frr-metrics-details.md#what-the-prototypes-checks-become)).

## Runtime shape of `frr-metrics`

With EGA #51, `frr-metrics` is a host binary built into the image and run by
`frr-metrics.service` with `--disable-metrics-auth` on `127.0.0.1:7573`. It reads FRR through the
vtysh socket, so it can change daemon configuration; CORENET-7704 reviews its privileges and
access path.

## Proposed units, ownership and e2e checks

EGA #51 owns `frr-metrics.service`; [#53](https://github.com/openshift/evpn-gateway-appliance/pull/53)'s e2e
covers the switch. FRR crash and reboot on RHEL 10 with SELinux enforcing is not yet tested.

## Scrape-path evidence

Cluster frr-k8s ServiceMonitors do not discover appliances, so any scrape path needs an explicit
target ([earlier analysis](https://github.com/openshift/evpn-gateway-appliance/blob/a7739d046379655fa628808ccb72d971cc0cc4c3/plans/context/evpn-aws/frr-metrics-details.md#scraping-expectations-dashboards-and-rules);
[options checked](https://github.com/openshift/evpn-gateway-appliance/blob/a7739d046379655fa628808ccb72d971cc0cc4c3/plans/context/evpn-aws/frr-metrics-details.md#scrape-path-evidence)).
