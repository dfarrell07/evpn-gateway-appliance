"""Check that playbooks, role files and scenarios only name inventory groups and variables that exist.

The staged e2e inventories (test/e2e/inventory/*: hosts.yml, group_vars, host_vars) define
the inventory schema. A branch written against an older schema can still pass every other
offline check while it names a group or variable the inventories no longer define, which
then fails only in a lab run, or worse, passes silently because `groups.get(..., [])` or
`| default(...)` hides it. This test reads the scanned files below and reports:

- a group in `groups['x']`, `groups.get('x')`, `groups.x` or a play's `hosts:` that no
  inventory defines and no `add_host`/`group_by` in the scanned files creates;
- an attribute read off `hostvars[...]` (`.x`, `['x']`, `map('extract', hostvars, 'x')`)
  that is neither defined (see below) nor an Ansible magic or `ansible_*` variable;
- an `evpn_*` or `onprem*` name in a Jinja expression that is not defined;
- a name from REMOVED (renamed or deleted by an inventory schema change) anywhere in a
  Jinja expression, or a role in REMOVED_ROLES;
- a role, imported playbook, scenario inventory, topology or scenario playbook that does
  not resolve to a file in this repository.

"Defined" is the union of every key (at any depth) in the inventories, role defaults, role
vars and argument_specs, plus every `vars:`, `set_fact`, `register`, `loop_var` and
`add_host` key and every Jinja `set`/`for`/`macro` name in the scanned files.

Limits, chosen to keep false positives near zero:
- Names other than `evpn_*`/`onprem*` and REMOVED are only checked after `hostvars`; a bare
  `foo` in a Jinja expression is not, since loop variables, filters and registered results
  are indistinguishable from it without evaluating the playbook.
- The defined set is global, not per scenario or per play: a name defined in one inventory
  or one role passes everywhere, and a `set_fact` in one file covers another.
- Names inside string literals are not checked except in the hostvars and groups forms
  above, so `selectattr('x', 'defined')` and `vars['x']` are not covered.
- `hosts:` terms that are `~regex` or contain `*` are skipped; `[0]`/`[0:1]` subscripts are
  stripped before the group lookup.
- Molecule scenarios (ansible/extensions) and test/preflight carry their own inventories
  and are not scanned.
"""

from pathlib import Path
import re
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
INVENTORIES = ROOT / "test/e2e/inventory"
COLLECTIONS = {"network.evpn_gateway": ROOT / "ansible", "network.evpn_gateway_test": ROOT / "test/ansible"}
ROLE_DIRS = [c / "roles" for c in COLLECTIONS.values()]

# Old names a branch may still use; each was removed from the inventory schema.
REMOVED = {
    "onprem_appliances": "#85 renamed the group to onprem",
    "stretches": "#85 renamed it to evpn_stretches",
    "private_ip": "#85 renamed it to evpn_bgp_ip",
    "trunk_interface": "#85 renamed it to evpn_trunk_interface",
    "infra_relay_host": "#85 removed it; the relay is groups['cloud_infra']",
    "infra_vpc_cidr": "#85 renamed it to evpn_aws_infra_vpc_cidr",
    "workload_vpc_cidr": "#85 renamed it to evpn_aws_workload_vpc_cidr",
    "ocp_pod_network_cidr": "#85 removed it",
    "frr_kubernetes_namespace": "#85 renamed it to evpn_bgp_workload_namespace",
    "frr_kubernetes_label": "#85 renamed it to evpn_bgp_workload_label",
}
REMOVED_ROLES = {"evpn_health_check": "CORENET-7499 moved health checks into the owning roles"}

MAGIC = {
    "groups", "hostvars", "group_names", "inventory_hostname", "inventory_hostname_short",
    "inventory_dir", "inventory_file", "play_hosts", "playbook_dir", "role_path", "omit",
    "item", "vars", "environment", "lookup", "query", "q", "true", "false", "none",
}
RAW_KEYS = {"when", "that", "failed_when", "changed_when", "until"}
JINJA = re.compile(r"\{\{(.*?)\}\}|\{%-?(.*?)-?%\}", re.S)
STRING = re.compile(r"'[^']*'|\"[^\"]*\"")
GROUP_REFS = re.compile(r"\bgroups(?:\[\s*['\"](\w+)['\"]\s*\]|\.get\(\s*['\"](\w+)['\"]|\.(\w+)\b)")
HOSTVARS_ATTR = re.compile(r"\bhostvars\[[^\]]*(?:\[[^\]]*\][^\]]*)*\](?:\.(\w+)|\[\s*['\"](\w+)['\"]\s*\])")
EXTRACT = re.compile(r"map\(\s*['\"]extract['\"]\s*,\s*hostvars\s*,\s*['\"](\w+)['\"]")
PREFIXED = re.compile(r"(?<![\w])(evpn_\w+|onprem\w*)")
WORDS = re.compile(r"(?<![\w.])([A-Za-z_]\w*)")
JINJA_DEFS = re.compile(r"\{%-?\s*(?:set|for|macro)\s+([\w\s,]+?)(?:\s*=|\s+in\b|\()")


def keys(node):
    """Yield every mapping key under node, at any depth."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield str(k)
            yield from keys(v)
    elif isinstance(node, list):
        for v in node:
            yield from keys(v)


def load_all(path):
    return [d for d in yaml.safe_load_all(path.read_text()) if d is not None]


def inventory_names():
    groups, hosts, names = {"all", "ungrouped"}, {"localhost"}, set()

    def walk(tree):
        for group, body in (tree or {}).items():
            groups.add(group)
            body = body or {}
            hosts.update(body.get("hosts") or {})
            walk(body.get("children"))

    for inv in INVENTORIES.iterdir():
        walk(yaml.safe_load((inv / "hosts.yml").read_text()))
        names.update(keys(yaml.safe_load((inv / "hosts.yml").read_text())))
        for sub in ("group_vars", "host_vars"):
            for f in (inv / sub).rglob("*") if (inv / sub).is_dir() else ():
                if f.is_file():
                    for doc in load_all(f):
                        names.update(keys(doc))
    return groups, hosts, names


def scanned_files():
    """Test and collection playbooks, role tasks/handlers/vars/templates, the IPsec renderer."""
    files = [p for c in COLLECTIONS.values() for p in (c / "playbooks").rglob("*.yml")]
    for roles in ROLE_DIRS:
        for sub in ("tasks", "handlers", "vars", "defaults", "templates"):
            files += [p for p in roles.glob(f"*/{sub}/**/*") if p.suffix in (".yml", ".j2")]
    files += sorted((ROOT / "test/ipsec").glob("*.yml"))
    return sorted(files)


class Doc:
    """One scanned file: its Jinja expressions, plays and the names it defines."""

    def __init__(self, path):
        self.path = path
        self.text = path.read_text()
        self.exprs, self.plays, self.roles, self.defines, self.new_groups = [], [], [], set(), set()
        self.defines.update(n.strip() for m in JINJA_DEFS.findall(self.text) for n in m.split(","))
        if path.suffix == ".j2":
            self.exprs = [a or b for a, b in JINJA.findall(self.text)]
            return
        for doc in load_all(path):
            if isinstance(doc, list) and path.parent.name == "playbooks":
                self.plays = [p for p in doc if isinstance(p, dict) and "hosts" in p]
            self.walk(doc, None)

    def walk(self, node, key):
        if isinstance(node, str):
            self.exprs += [node] if key in RAW_KEYS else [a or b for a, b in JINJA.findall(node)]
        elif isinstance(node, list):
            for v in node:
                if key == "roles":
                    self.roles.append(v if isinstance(v, str) else v.get("role") or v.get("name"))
                self.walk(v, key)
        elif isinstance(node, dict):
            for k, v in node.items():
                short = str(k).rsplit(".", 1)[-1]
                if short in ("vars", "set_fact", "add_host", "module_defaults") and isinstance(v, dict):
                    self.defines.update(map(str, v))
                if short in ("register", "loop_var") and isinstance(v, str):
                    self.defines.add(v)
                if short in ("add_host", "group_by") and isinstance(v, dict):
                    for g in ("groups", "group", "key"):
                        val = v.get(g)
                        self.new_groups.update([val] if isinstance(val, str) else val or [])
                if short in ("include_role", "import_role") and isinstance(v, dict):
                    self.roles.append(v.get("name"))
                if short == "import_playbook" and isinstance(v, str):
                    self.roles.append(("playbook", v))
                self.walk(v, short)


def host_terms(pattern):
    """Group or host names in a hosts: pattern, without &/! and [0] or [0:1] subscripts.

    Splits on , and on : outside brackets; skips ~regex terms and wildcards.
    """
    for term in re.split(r"[,:](?![^\[]*\])", pattern):
        term = re.sub(r"\[[^\]]*\]$", "", term.strip().lstrip("&!"))
        if term and not term.startswith("~") and "*" not in term:
            yield term


def role_exists(name):
    if "." in name:
        prefix, role = name.rsplit(".", 1)
        return prefix in COLLECTIONS and (COLLECTIONS[prefix] / "roles" / role).is_dir()
    return any((d / name).is_dir() for d in ROLE_DIRS)


def find_problems():
    groups, hosts, names = inventory_names()
    for roles in ROLE_DIRS:
        for f in [*roles.glob("*/defaults/*.yml"), *roles.glob("*/vars/*.yml"), *roles.glob("*/meta/argument_specs.yml")]:
            for doc in load_all(f):
                names.update(keys(doc))
    docs = [Doc(p) for p in scanned_files()]
    for d in docs:
        names |= d.defines
        groups |= d.new_groups
    problems = []

    def report(doc, what, name, why=""):
        problems.append(f"{doc.path.relative_to(ROOT)}: {what} {name!r}{' (' + why + ')' if why else ''}")

    for d in docs:
        for expr in d.exprs:
            for g in filter(None, (x for m in GROUP_REFS.findall(expr) for x in m)):
                if g not in groups and g not in ("get", "keys", "items", "values"):
                    report(d, "undefined group", g, REMOVED.get(g, ""))
            attrs = [a or b for a, b in HOSTVARS_ATTR.findall(expr)] + EXTRACT.findall(expr)
            for a in attrs:
                if a not in names and a not in MAGIC and not a.startswith("ansible_"):
                    report(d, "undefined hostvars attribute", a, REMOVED.get(a, ""))
            code = STRING.sub("''", expr)
            for n in set(PREFIXED.findall(code)) - names:
                report(d, "undefined variable", n)
            for n in set(WORDS.findall(code)) & REMOVED.keys():
                report(d, "removed variable", n, REMOVED[n])
        for play in d.plays:
            pattern = play["hosts"]
            if isinstance(pattern, str) and "{" not in pattern:
                for term in host_terms(pattern):
                    if term not in groups and term not in hosts:
                        report(d, "undefined hosts: group", term, REMOVED.get(term, ""))
        for ref in filter(None, d.roles):
            if isinstance(ref, tuple):
                if "{" not in ref[1] and not (d.path.parent / ref[1]).is_file() and not playbook_exists(ref[1]):
                    report(d, "missing playbook", ref[1])
            elif "{" not in ref:
                if ref.rsplit(".", 1)[-1] in REMOVED_ROLES:
                    report(d, "removed role", ref, REMOVED_ROLES[ref.rsplit(".", 1)[-1]])
                elif not role_exists(ref):
                    report(d, "missing role", ref)
    return problems


def playbook_exists(fqcn):
    prefix, _, name = fqcn.rpartition(".")
    return prefix in COLLECTIONS and (COLLECTIONS[prefix] / "playbooks" / f"{name}.yml").is_file()


def scenario_problems():
    problems = []
    for env in sorted((ROOT / "test/e2e/scenarios").glob("*.env")):
        text = env.read_text()
        rel = env.relative_to(ROOT)
        for inv in re.findall(r"EGA_INVENTORY:-([\w/.-]+)\}", text):
            if not (ROOT / "test/e2e" / inv / "hosts.yml").is_file():
                problems.append(f"{rel}: missing inventory {inv!r}")
        for topo in re.findall(r"^EGA_TOPOLOGY=([\w.-]+)", text, re.M):
            if not (ROOT / "test/e2e/topology" / topo).is_file():
                problems.append(f"{rel}: missing topology {topo!r}")
        for book in re.findall(r"\b(network\.evpn_gateway(?:_test)?\.\w+)", text):
            if not playbook_exists(book):
                problems.append(f"{rel}: missing playbook {book!r}")
    return problems


class InventoryRefsTest(unittest.TestCase):
    def test_references_match_staged_inventories(self):
        problems = sorted(set(find_problems()))
        if problems:
            self.fail("names the staged inventories do not define:\n" + "\n".join(problems))

    def test_scenarios_resolve(self):
        problems = scenario_problems()
        if problems:
            self.fail("scenario references that do not resolve:\n" + "\n".join(problems))

    def test_detects_old_schema(self):
        """The patterns above must see the forms an old-schema branch uses."""
        expr = "groups.get('onprem_appliances', []) | length == 2 and stretches | length > 0"
        self.assertEqual([x for m in GROUP_REFS.findall(expr) for x in m if x], ["onprem_appliances"])
        self.assertIn("stretches", set(WORDS.findall(STRING.sub("''", expr))) & REMOVED.keys())
        self.assertEqual(HOSTVARS_ATTR.findall("hostvars[groups['onprem'] | first].private_ip"), [("private_ip", "")])
        self.assertEqual(EXTRACT.findall("map('extract', hostvars, 'private_ip')"), ["private_ip"])

    def test_host_patterns(self):
        """Valid hosts: forms reduce to their group names."""
        cases = {
            "onprem": ["onprem"],
            "onprem[0]": ["onprem"],
            "onprem[-1]": ["onprem"],
            "onprem[0:1]": ["onprem"],
            "onprem[1:]": ["onprem"],
            "onprem:cloud_infra": ["onprem", "cloud_infra"],
            "onprem,cloud_infra": ["onprem", "cloud_infra"],
            "onprem:!cloud_infra": ["onprem", "cloud_infra"],
            "onprem:&cloud_infra": ["onprem", "cloud_infra"],
            "onprem[0:1]:&cloud_infra[0]:!edge_hosts": ["onprem", "cloud_infra", "edge_hosts"],
            "~relay-.*": [],
            "appliance-*": [],
        }
        for pattern, want in cases.items():
            with self.subTest(pattern=pattern):
                self.assertEqual(list(host_terms(pattern)), want)
        self.assertEqual(list(host_terms("onprem_appliances[0]")), ["onprem_appliances"])


if __name__ == "__main__":
    unittest.main()
