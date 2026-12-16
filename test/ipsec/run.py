#!/usr/bin/env python3
"""Render the real IPsec pair and exercise uplink discovery without target or AWS access."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml


def main():
    if Path(sys.argv[0]).name == "ip":
        # IPsec uplinks are inventory-derived; no route probe may run, before or after deploy.
        sys.exit("unexpected uplink probe: " + " ".join(sys.argv[1:]))
    if Path(sys.argv[0]).name == "ping":
        sys.exit("gateway probes must originate in a simulated host namespace")
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="ega-ipsec-pair-") as tmp:
        Path(tmp, "ip").symlink_to(Path(__file__).resolve())
        env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"],
                   ANSIBLE_ROLES_PATH=str(root / "ansible/roles"))
        failed = 0

        def check(name, args, want, success=False, forbidden=()):
            nonlocal failed
            result = subprocess.run(["ansible-playbook", *args], env=env, capture_output=True, text=True)
            output = result.stdout + result.stderr
            ok = ((result.returncode == 0) == success and want in output
                  and not any(text in output for text in forbidden))
            print(("ok  " if ok else "FAIL") + " " + name)
            if not ok:
                print((result.stdout + result.stderr)[-4000:])
                failed += 1

        check("IPsec pair uses both tunnel uplinks without probing routes",
              ["-i", str(root / "test/e2e/inventory/ipsec/hosts.yml"), str(root / "test/ipsec/render.yml")],
              "failed=0", success=True)
        inventory = yaml.safe_load((root / "ansible/extensions/molecule/deploy/validation/inventory-ipsec.yml").read_text())
        appliances = inventory["all"]["children"]["onprem"]["hosts"]
        peer = appliances["appliance-peer"]
        inv = Path(tmp, "hosts.yml")
        for limit in ("relay-valid", "appliance-valid"):
            for address, want in (("10.44.44.5", "UNREACHABLE!"),
                                  ("10.55.55.5", "UNREACHABLE!"),
                                  ("10.44.44.1", "distinct")):
                peer["evpn_bgp_ip"] = address
                inv.write_text(yaml.safe_dump(inventory))
                check("per-appliance VTEP validation under --limit " + limit + ": " + address,
                      ["-i", str(inv), str(root / "ansible/playbooks/deploy.yml"), "--limit", limit], want)
        # Inventory checks must not need endpoints, keys, workload discovery or target access.
        fixture = root / "ansible/extensions/molecule/deploy/validation/inventory-ipsec.yml"
        inventory = yaml.safe_load(fixture.read_text())
        inventory["all"]["children"]["cloud_workload"]["hosts"] = {}
        for appliance in inventory["all"]["children"]["onprem"]["hosts"].values():
            appliance["evpn_aws_vpn_tunnels"] = [{"inside_cidr": tunnel["inside_cidr"]}
                                               for tunnel in appliance["evpn_aws_vpn_tunnels"]]
        inv.write_text(yaml.safe_dump(inventory))
        check("CIDR-only IPsec inventory validates without workload hosts",
              ["-i", str(inv), str(root / "ansible/playbooks/validate-deploy-inputs.yml")],
              "failed=0", success=True)
        inventory["all"]["children"]["onprem"]["vars"]["evpn_aws_vpn_bgp_asn"] = 64599
        inv.write_text(yaml.safe_dump(inventory))
        check("deployment validation accepts a custom TGW ASN",
              ["-i", str(inv), str(root / "ansible/playbooks/validate-deploy-inputs.yml")],
              "failed=0", success=True)
        del inventory["all"]["children"]["onprem"]["vars"]["evpn_aws_vpn_bgp_asn"]
        inv.write_text(yaml.safe_dump(inventory))
        check("CIDR-only IPsec inventory leaves AWS ASN for discovery",
              ["-i", str(inv), str(root / "ansible/playbooks/validate-deploy-inputs.yml")],
              "failed=0", success=True)
        check("AWS VPN appliance inputs do not require an AWS ASN",
              ["-i", str(inv), str(root / "test/ipsec/render.yml"), "--tags", "vpn_inputs"],
              "failed=0", success=True)
        inventory["all"]["hosts"] = {"localhost": {"ansible_connection": "local"}}
        inventory["all"]["children"]["onprem"]["vars"]["evpn_aws_vpn_bgp_asn"] = 64599
        public_ips = ("8.8.8.8", "8.8.4.4")  # public-safe: ok — public Google DNS, never contacted.
        for appliance, address in zip(inventory["all"]["children"]["onprem"]["hosts"].values(), public_ips):
            appliance["evpn_aws_vpn_customer_gateway_ip"] = address
        inv.write_text(yaml.safe_dump(inventory))
        check("AWS provisioning rejects a custom TGW ASN before contacting AWS",
              ["-i", str(inv), str(root / "ansible/playbooks/provision-aws.yml"),
               "-e", "evpn_aws_admin_cidr=192.0.2.200/32"],
              "item.aws_bgp_asn is undefined or item.aws_bgp_asn == 64512",
              forbidden=("Look up project VPN connections", "Look up CentOS Stream 10 AMI", "Create Infra VPC", "TEST_ONLY_EGA_IPSEC"))
        for field, want in (
                ("evpn_aws_vpn_customer_gateway_ip", "missing required arguments: evpn_aws_vpn_customer_gateway_ip"),
                ("evpn_bgp_asn", "missing required arguments: evpn_bgp_asn"),
                ("evpn_aws_vpn_tunnels", "missing required arguments: evpn_aws_vpn_tunnels")):
            inventory = yaml.safe_load(fixture.read_text())
            inventory["all"]["hosts"] = {"localhost": {
                "ansible_connection": "local",
                field: inventory["all"]["children"]["onprem"]["hosts"]["appliance-peer"][field]}}
            del inventory["all"]["children"]["onprem"]["hosts"]["appliance-peer"][field]
            inv.write_text(yaml.safe_dump(inventory))
            check("AWS VPN inputs reject missing host input despite caller value: " + field,
                  ["-i", str(inv), str(root / "test/ipsec/render.yml"), "--tags", "vpn_inputs"], want,
                  forbidden=("TEST_ONLY_EGA_IPSEC",))
            check("AWS role main rejects missing host input despite caller value: " + field,
                  ["-i", str(inv), str(root / "ansible/playbooks/provision-aws.yml"),
                   "-e", "evpn_aws_admin_cidr=192.0.2.200/32"],
                  f"has no attribute '{field}'",
                  forbidden=("Look up CentOS Stream 10 AMI", "Create Infra VPC", "TEST_ONLY_EGA_IPSEC"))
        for missing in (True, False):
            inventory = yaml.safe_load(fixture.read_text())
            inventory["all"]["hosts"] = {"localhost": {"ansible_connection": "local"}}
            if missing:
                del inventory["all"]["children"]["onprem"]
            else:
                inventory["all"]["children"]["onprem"]["hosts"] = {}
            inv.write_text(yaml.safe_dump(inventory))
            check(f"AWS VPN inputs reject {'missing' if missing else 'empty'} onprem inventory",
                  ["-i", str(inv), str(root / "test/ipsec/render.yml"), "--tags", "vpn_inputs"],
                  "Define the appliances and their VPN inputs in onprem inventory.",
                  forbidden=("TEST_ONLY_EGA_IPSEC",))
            check(f"AWS provisioning rejects {'missing' if missing else 'empty'} onprem inventory",
                  ["-i", str(inv), str(root / "ansible/playbooks/provision-aws.yml"),
                   "-e", "evpn_aws_admin_cidr=192.0.2.200/32"],
                  "Define the appliances in onprem before provisioning AWS infrastructure.",
                  forbidden=("Look up CentOS Stream 10 AMI", "Create Infra VPC", "TEST_ONLY_EGA_IPSEC"))
        for address in (None, "not-an-address"):
            inventory = yaml.safe_load(fixture.read_text())
            inventory["all"]["hosts"] = {"localhost": {"ansible_connection": "local"}}
            peer = inventory["all"]["children"]["onprem"]["hosts"]["appliance-peer"]
            if address is None:
                del peer["evpn_bgp_ip"]
            else:
                peer["evpn_bgp_ip"] = address
            inv.write_text(yaml.safe_dump(inventory))
            check(f"AWS provisioning rejects appliance BGP address {address}",
                  ["-i", str(inv), str(root / "ansible/playbooks/provision-aws.yml"),
                   "-e", "evpn_aws_admin_cidr=192.0.2.200/32"],
                  ("has no attribute 'evpn_bgp_ip'" if address is None else
                   "set evpn_bgp_ip to the appliance's plain IPv4 address in inventory."),
                  forbidden=("Look up CentOS Stream 10 AMI", "Create Infra VPC", "TEST_ONLY_EGA_IPSEC"))
        for group, count, want in (("cloud_infra", 0, "Define exactly one relay host in cloud_infra"),
                                   ("cloud_infra", 3, "Define exactly one relay host in cloud_infra"),
                                   ("onprem", 0, "Define on-prem peer addresses and ASNs in onprem")):
            inventory = yaml.safe_load(fixture.read_text())
            hosts = inventory["all"]["children"][group]["hosts"]
            if count == 0:
                hosts.clear()
            else:
                for extra in range(count - 1):
                    hosts[f"relay-extra-{extra}"] = dict(hosts["relay-valid"], evpn_bgp_ip=f"10.100.0.{extra + 2}")
            inv.write_text(yaml.safe_dump(inventory))
            for playbook in ("validate-deploy-inputs", "health_check"):
                check(f"{playbook} rejects {count} hosts in {group}",
                      ["-i", str(inv), str(root / f"ansible/playbooks/{playbook}.yml")], want,
                      forbidden=("PLAY [Check relay and appliance health]", "UNREACHABLE!", "TEST_ONLY_EGA_IPSEC"))
        inventory = yaml.safe_load(fixture.read_text())
        relays = inventory["all"]["children"]["cloud_infra"]["hosts"]
        relays["relay-second"] = dict(relays["relay-valid"], evpn_bgp_ip="10.100.0.2", evpn_bgp_asn=64599)
        inv.write_text(yaml.safe_dump(inventory))
        check("validate-deploy-inputs accepts two relays on a routed transport",
              ["-i", str(inv), str(root / "ansible/playbooks/validate-deploy-inputs.yml")], "failed=0", success=True)
        complete = yaml.safe_load(fixture.read_text())["all"]["children"]["onprem"]["hosts"]["appliance-valid"]["evpn_aws_vpn_tunnels"]
        for field, value, want in (
                ("evpn_aws_vpn_bgp_asn", 0, "distinct canonical link-local /30 inside networks"),
                ("evpn_aws_vpn_bgp_asn", 65044, "distinct canonical link-local /30 inside networks"),
                ("evpn_aws_vpn_customer_gateway_ip", "not-an-address", "Validate the IPsec customer gateway and tunnel count"),
                ("evpn_aws_vpn_tunnels", [{"inside_cidr": "169.254.10.0/30"}], "Validate the IPsec customer gateway and tunnel count"),
                ("evpn_aws_vpn_tunnels", [{"inside_cidr": "10.0.0.0/30"}, {"inside_cidr": "169.254.11.0/30"}],
                 "distinct canonical link-local /30 inside networks"),
                ("evpn_aws_vpn_tunnels", [dict(complete[0], inside_cidr={"invalid": "BAD_TEST_ONLY_PSK!"}), complete[1]],
                 "distinct canonical link-local /30 inside networks"),
                ("evpn_aws_vpn_tunnels", [{key: value for key, value in complete[0].items() if key != "inside_cidr"}, complete[1]],
                 "distinct canonical link-local /30 inside networks"),
                ("evpn_aws_vpn_tunnels", ["BAD_TEST_ONLY_PSK!", complete[1]],
                 "distinct canonical link-local /30 inside networks"),
                ("evpn_aws_vpn_tunnels", [dict(complete[0], outside_ip="not-an-address"), complete[1]],
                 "valid, distinct tunnel IPv4 outside addresses"),
                ("evpn_aws_vpn_tunnels", [dict(complete[0], outside_ip={"invalid": "BAD_TEST_ONLY_PSK!"}), complete[1]],
                 "valid, distinct tunnel IPv4 outside addresses"),
                ("evpn_aws_vpn_tunnels", [dict(complete[0], outside_ip=complete[1]["outside_ip"]), complete[1]],
                 "valid, distinct tunnel IPv4 outside addresses"),
                ("evpn_aws_vpn_tunnels", [dict(complete[0], secret_preshared_key="BAD_TEST_ONLY_PSK!"), complete[1]],
                 "Validate each IPsec tunnel's key"),
                ("evpn_aws_vpn_tunnels", [dict(complete[0], secret_preshared_key={"invalid": "BAD_TEST_ONLY_PSK!"}), complete[1]],
                 "Validate each IPsec tunnel's key")):
            inventory = yaml.safe_load(fixture.read_text())
            inventory["all"]["children"]["onprem"]["hosts"]["appliance-valid"][field] = value
            inv.write_text(yaml.safe_dump(inventory))
            check("invalid IPsec input stops before any deployment: " + field,
                  ["-i", str(inv), str(root / "ansible/playbooks/deploy.yml"), "--limit", "cloud_infra:onprem"], want,
                  forbidden=("PLAY [Deploy ", "UNREACHABLE!", "TEST_ONLY_EGA_IPSEC", "BAD_TEST_ONLY_PSK"))
        # Namespace ping remains a real, failing check, and runs on the edge when present.
        inv.write_text(yaml.safe_dump({"all": {"vars": {"ansible_connection": "local"}, "children": {
            "onprem": {"hosts": {"appliance-a": {}, "appliance-b": {}}},
            "edge_hosts": {"hosts": {"edge": {}}}}}}))
        Path(tmp, "ping").symlink_to(Path(__file__).resolve())
        # A separate stub rejects appliance-originated ping and checks the exact namespace command.
        Path(tmp, "ip").unlink()
        Path(tmp, "ip").write_text("""#!/bin/sh
case "$*" in
    "netns exec vm-production ping -c 2 -W 3 10.42.1.2")
        echo 2 >> "$PROBE_COUNTS"
        # The first two warm-ups see a flooded reply, so their callers have to probe again.
        if mkdir "$PROBE_COUNTS.1" 2>/dev/null || mkdir "$PROBE_COUNTS.2" 2>/dev/null; then echo "+1 duplicates"; fi ;;
    "netns exec vm-production ping -c 5 -W 3 10.42.1.2") echo 5 >> "$PROBE_COUNTS"; echo "$PROBE_SUMMARY"; exit "$PROBE_RC" ;;
    *) exit 99 ;;
esac
""")
        Path(tmp, "ip").chmod(0o755)
        counts = Path(tmp, "probe-counts")
        for summary, rc, success in (
                ("5 packets transmitted, 5 received, 0% packet loss", 0, True),
                ("5 packets transmitted, 4 received, 20% packet loss", 0, False),
                ("5 packets transmitted, 5 received, +1 duplicates, 0% packet loss", 0, False),
                ("", 0, False),
                ("5 packets transmitted, 5 received, 0% packet loss", 2, False)):
            counts.write_text("")
            for seen in Path(tmp).glob("probe-counts.*"):
                seen.rmdir()
            env.update(PROBE_RC=str(rc), PROBE_SUMMARY=summary, PROBE_COUNTS=str(counts))
            check(f"simulated-host gateway probe rc={rc}, summary={summary!r}",
                  ["-v", "-i", str(inv), str(root / "test/ipsec/healthcheck.yml")],
                  "appliance-b -> edge", success=success)
            # Two duplicated warm-ups, then a clean one and one measured batch per appliance, all on the shared edge.
            if sorted(counts.read_text().splitlines()) != ["2", "2", "2", "2", "5", "5"]:
                print("FAIL unexpected namespace ping counts:", counts.read_text().splitlines())
                failed += 1
        return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
