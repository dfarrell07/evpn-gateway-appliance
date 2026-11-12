#!/usr/bin/env python3
"""Check dashboard datasource variables, target scope, panel IDs and PromQL offline."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

STRING = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`[^`]*`)"""
SELECTOR = re.compile(rf"""{STRING}|#[^\n]*|(?<![\w:])(frrk8s_[\w:]*|up)(?![\w:])\s*(\{{(?:{STRING}|[^{{}}"'`])*\}})?""")


def check(path):
    panels = json.loads(Path(path).read_text())["panels"]
    ids, rules = set(), []
    while panels:
        panel = panels.pop(0)
        panels.extend(panel.get("panels", []))
        pid = panel["id"]
        if pid in ids:
            raise ValueError(f"duplicate panel id {pid}")
        ids.add(pid)
        for index, item in enumerate([panel, *panel.get("targets", [])]):
            source = item.get("datasource", {})
            if (source.get("uid") if isinstance(source, dict) else source) != "${datasource}":
                raise ValueError(f"panel {pid} item {index}: datasource must be ${{datasource}}")
        for index, target in enumerate(panel.get("targets", [])):
            expr = target.get("expr", "")
            for match in SELECTOR.finditer(expr):
                matchers = re.findall(rf'(\w+)\s*(=~|!~|!=|=)\s*({STRING})', match[2] or "")
                if match[1] and any((label, "=~", f'"${label}"') not in matchers for label in ("job", "instance")):
                    raise ValueError(f'panel {pid} target {target.get("refId", index)}: {match[1]} selector requires job=~"$job" and instance=~"$instance"')
            expr = expr.replace("$job", ".*").replace("$instance", ".*").replace("$__rate_interval", "1m")
            rules.append({"record": f"panel_{pid}_target_{index}", "expr": expr})
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as tmp:
        json.dump({"groups": [{"name": "dashboard", "rules": rules}]}, tmp)
        tmp.flush()
        result = subprocess.run([os.environ.get("PROMTOOL", "promtool"), "check", "rules", tmp.name], capture_output=True, text=True)
        if result.returncode:
            raise ValueError(f"invalid PromQL:\n{result.stdout}{result.stderr}")
    print(f"{path}: SUCCESS ({len(rules)} dashboard expressions)")


for path in sys.argv[1:]:
    try:
        check(path)
    except (OSError, ValueError) as error:
        sys.exit(f"{path}: {error}")
