"""Build the domain catalogue: the domains of the integrations that ship with
Home Assistant core, and what each is a domain for, found in its source
without importing or running any of it.

Run by dev/catalogues.py, which builds the event catalogue too, from the same
scan of the same source. Writes dev/domains/domains.json, after applying
dev/domains/overrides.toml. Standard library only, as dev/events/scan.py is.

Most of it is declared rather than inferred: a domain is a directory with a
manifest.json, its platforms are the modules in it named for an entity domain,
and its actions are described in services.yaml.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
SOURCE_URL = "https://github.com/home-assistant/core/tree/{version}/{{path}}"

# What a domain is for, beyond naming its integration
ENTITY = "entity"  # the first part of an entity id: light.kitchen
ACTION = "action"  # the first part of an action: light.turn_on
ROLES = (ENTITY, ACTION)

# A manifest without an integration_type
NOT_SET = "not_set"
# services.yaml's top level keys, which is all that's wanted from it: the
# standard library has no YAML parser
_ACTION = re.compile(r"^([a-z0-9_]+):", re.MULTILINE)


@dataclass
class Entry:
    domain: str
    name: str
    type: str
    # Its directory in Home Assistant's repository, for the catalogue's source_url
    path: str
    roles: list[str] = field(default_factory=list)
    # The entity domains it provides entities for
    platforms: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    # Event types it fires on the bus, from the event catalogue
    events: list[str] = field(default_factory=list)
    # major.minor, which its saved config entries are migrated by
    config_version: str | None = None
    # What a virtual integration points to
    supported_by: str | None = None
    iot_standards: list[str] | None = None
    note: str | None = None
    # On the dev branch, not yet in a release - its path is dev's (dev_source_url)
    upcoming: bool | None = None
    # In the release, but gone from the dev branch
    going: bool | None = None


class Domains:
    """The domains in one source tree, from the event catalogue's `Scan` of
    it, which has already parsed every module."""

    def __init__(self, scan: Any) -> None:
        self.scan = scan
        self.platforms = self._entity_platforms()
        self.entity_domains = self.platforms | self._entity_components()

    def _entity_platforms(self) -> set[str]:
        """Core's own generated list of the domains integrations provide
        entities for."""
        module = self.scan.modules.get("homeassistant.generated.entity_platforms")
        return {
            node.value.value
            for cls in (module.tree.body if module else [])
            if isinstance(cls, ast.ClassDef)
            for node in cls.body
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        }

    def _entity_components(self) -> set[str]:
        """Domains with entities of their own, which no other integration
        provides, so aren't in that list: `EntityComponent(LOGGER, DOMAIN, hass)`."""
        found = set()
        for module in self.scan.modules.values():
            if not {"EntityComponent", "entity_component"} & (module.imported.keys() | module.modules.keys()):
                continue
            for node in ast.walk(module.tree):
                if not isinstance(node, ast.Call) or len(node.args) < 2:
                    continue
                # EntityComponent[Person](...) as well as EntityComponent(...)
                called = node.func.value if isinstance(node.func, ast.Subscript) else node.func
                if getattr(called, "attr", getattr(called, "id", "")) == "EntityComponent":
                    domain = self.scan.string(module.name, node.args[1])
                    if domain is not None:
                        found.add(domain)
        return found

    def _class(self, module: str, name: str, depth: int = 0) -> tuple[str, ast.ClassDef] | None:
        found = self.scan.modules.get(module)
        if found is None or depth > 10:
            return None
        for node in found.tree.body:
            if isinstance(node, ast.ClassDef) and node.name == name:
                return module, node
        if name in found.imported:
            origin, original = found.imported[name]
            return self._class(origin, original, depth + 1)
        return None

    def _class_int(self, module: str, cls: ast.ClassDef, name: str, depth: int = 0) -> int | None:
        """A class attribute's value, its own or inherited."""
        for node in cls.body:
            target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
            if isinstance(target, ast.Name) and target.id == name:
                return self._int(module, getattr(node, "value", None))
        for base in cls.bases:
            where = self._class(module, base.id) if isinstance(base, ast.Name) and depth < 10 else None
            if where is not None and (value := self._class_int(*where, name, depth + 1)) is not None:
                return value
        return None

    def _int(self, module: str, node: ast.expr | None) -> int | None:
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, int) else None
        if node is not None and (where := self.scan.resolve_node(module, node)) is not None:
            target, name = where
            value = self.scan.modules[target].assigned[name][0]
            return value.value if isinstance(value, ast.Constant) and isinstance(value.value, int) else None
        return None

    def _config_version(self, domain: str, manifest: dict[str, Any]) -> str | None:
        name = f"homeassistant.components.{domain}.config_flow"
        module = self.scan.modules.get(name)
        for cls in module.tree.body if module else []:
            if isinstance(cls, ast.ClassDef) and any(k.arg == "domain" for k in cls.keywords):
                # 1.1 is ConfigFlow's own default
                major = self._class_int(name, cls, "VERSION") or 1
                return f"{major}.{self._class_int(name, cls, 'MINOR_VERSION') or 1}"
        # One made by a helper, such as register_discovery_flow, at the default
        return "1.1" if manifest.get("config_flow") else None

    def entries(self) -> list[Entry]:
        source: Path = self.scan.source
        found = []
        for path in sorted((source / "components").glob("*/manifest.json")):
            manifest = json.loads(path.read_text(encoding="utf-8"))
            folder = path.parent
            domain = manifest["domain"]
            described = folder / "services.yaml"
            actions = _ACTION.findall(described.read_text(encoding="utf-8")) if described.is_file() else []
            has = {ENTITY: domain in self.entity_domains, ACTION: bool(actions)}
            found.append(
                Entry(
                    domain=domain,
                    name=manifest.get("name", domain),
                    type=manifest.get("integration_type", NOT_SET),
                    path=folder.relative_to(source.parent).as_posix(),
                    roles=[role for role in ROLES if has[role]],
                    platforms=sorted(
                        p for p in self.platforms if (folder / f"{p}.py").is_file() or (folder / p).is_dir()
                    ),
                    actions=sorted(actions),
                    config_version=self._config_version(domain, manifest),
                    supported_by=manifest.get("supported_by"),
                    iot_standards=manifest.get("iot_standards"),
                )
            )
        return found


def compare_dev(release: list[Entry], dev: list[Entry]) -> list[Entry]:
    """Mark the release's domains that the dev branch no longer has as going,
    and give back dev's domains the release hasn't got, marked upcoming."""
    released, on_dev = {e.domain for e in release}, {e.domain for e in dev}
    for entry in release:
        if entry.domain not in on_dev:
            entry.going = True
    upcoming = [entry for entry in dev if entry.domain not in released]
    for entry in upcoming:
        entry.upcoming = True
    return upcoming


def apply_overrides(entries: list[Entry], overrides: dict[str, Any]) -> list[str]:
    """Add to entries from overrides.toml. Returns the overrides that matched
    nothing, so a stale one is noticed."""
    by_domain = {e.domain: e for e in entries}
    unused = []
    for fix in overrides.get("fix", []):
        entry = by_domain.get(fix["domain"])
        if entry is None:
            unused.append(fix["domain"])
            continue
        entry.roles = [role for role in ROLES if role in entry.roles or role in fix.get("roles", [])]
        entry.note = fix.get("note", entry.note)
    return unused


def _add_events(entries: list[Entry], events: list[dict[str, Any]]) -> None:
    """Each domain's events on the bus. An upcoming event is only listed for
    an upcoming domain: this is about domains, and the event catalogue has it."""
    by_domain = {e.domain: e for e in entries}
    for event in events:
        entry = by_domain.get(event.get("domain") or "")
        if entry is None or event["kind"] != "event" or not event.get("event_type"):
            continue
        if bool(event.get("upcoming")) == bool(entry.upcoming) and event["event_type"] not in entry.events:
            entry.events.append(event["event_type"])
    for entry in entries:
        entry.events.sort()


def catalogue(
    scan: Any,
    version: str,
    overrides: dict[str, Any],
    events: list[dict[str, Any]],
    dev: Any | None = None,
    dev_ref: str | None = None,
) -> dict[str, Any]:
    """The catalogue of a release's domains, from the event catalogue's `Scan`
    of it, and that catalogue's `events`. With `dev`, a `Scan` of the dev
    branch at commit `dev_ref`, its upcoming and going domains too."""
    entries = Domains(scan).entries()
    if dev is not None:
        entries += compare_dev(entries, Domains(dev).entries())
    for stale in apply_overrides(entries, overrides):
        print(f"domains/overrides.toml: nothing matches {stale}", file=sys.stderr)
    _add_events(entries, events)
    entries.sort(key=lambda e: e.domain)
    released = [e for e in entries if not e.upcoming]
    result: dict[str, Any] = {"home_assistant": version, "source_url": SOURCE_URL.format(version=version)}
    if dev is not None and dev_ref:
        result["dev"] = dev_ref
        result["dev_source_url"] = SOURCE_URL.format(version=dev_ref)
    result["counts"] = {
        "domains": len(released),
        **{role: sum(role in e.roles for e in released) for role in ROLES},
        "types": dict(sorted(Counter(e.type for e in released).items())),
    }
    if dev is not None:
        result["dev_counts"] = {
            "upcoming": sum(bool(e.upcoming) for e in entries),
            "going": sum(bool(e.going) for e in entries),
        }
    result["domains"] = [{k: v for k, v in asdict(e).items() if v not in (None, [])} for e in entries]
    return result


def same(old: dict[str, Any], new: dict[str, Any]) -> bool:
    """Whether two catalogues differ only in the release and dev commit they
    were made from."""
    return all(old.get(key) == new.get(key) for key in ("domains", "counts", "dev_counts"))


def dumps(result: dict[str, Any]) -> str:
    """JSON with a line for each domain, so a change to one is a one line
    diff, and the file is half the size."""
    head = json.dumps({k: v for k, v in result.items() if k != "domains"}, indent=1, ensure_ascii=False)
    rows = ",\n".join("  " + json.dumps(e, ensure_ascii=False) for e in result["domains"])
    return f'{head.removesuffix("\n}")},\n "domains": [\n{rows}\n ]\n}}\n'
