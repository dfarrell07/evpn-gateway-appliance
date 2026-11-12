#!/usr/bin/env python3
"""Check Grafana dashboards: datasource variable, job/instance scope, unique panel IDs, PromQL."""
import json
import os
import re
import subprocess
import sys
import tempfile

# Every frrk8s_* or up selector must start with the dashboard's job/instance filter.
UNSCOPED = re.compile(r'\b(frrk8s_\w+|up)\b(?!\{job=~"\$job", instance=~"\$instance")')


def panels(items):
    for panel in items:
        yield panel
        yield from panels(panel.get("panels", []))  # collapsed rows nest their panels


def check(path):
    with open(path) as f:
        dashboard = json.load(f)
    ids, rules = set(), []
    for panel in panels(dashboard["panels"]):
        pid = panel["id"]
        if pid in ids:
            raise ValueError(f"duplicate panel id {pid}")
        ids.add(pid)
        for item in [panel, *panel.get("targets", [])]:
            source = item.get("datasource")
            if not isinstance(source, dict) or source.get("uid") != "${datasource}":
                raise ValueError(f"panel {pid}: datasource must be ${{datasource}}")
        for target in panel.get("targets", []):
            expr = target["expr"]
            if m := UNSCOPED.search(expr):
                raise ValueError(f'panel {pid}: {m[1]} lacks {{job=~"$job", instance=~"$instance"}}')
            for var, value in (("$job", ".*"), ("$instance", ".*"), ("$__rate_interval", "1m")):
                expr = expr.replace(var, value)
            rules.append({"record": f"panel_{pid}_{target['refId']}", "expr": expr})
    # promtool has no expression-only check, so compile the queries as recording rules.
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as tmp:
        json.dump({"groups": [{"name": "dashboard", "rules": rules}]}, tmp)
        tmp.flush()
        result = subprocess.run([os.environ.get("PROMTOOL", "promtool"), "check", "rules", tmp.name],
                                capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"invalid PromQL:\n{result.stdout}{result.stderr}")
    print(f"{path}: {len(rules)} queries OK")


for path in sys.argv[1:]:
    try:
        check(path)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"{path}: {error}")
