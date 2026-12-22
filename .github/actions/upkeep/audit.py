"""The weekly upkeep's dependency fixes, from `uv audit --output-format json`.

    python audit.py AUDIT_JSON PYPROJECT

For each vulnerable package: the lowest version that fixes every advisory found for it. Writes
- the `uv lock` arguments that move the lock there (`-P 'name>=version'`), one per line, to
  `upgrades.txt`;
- pyproject.toml with each declared requirement that still allows the vulnerable version raised to
  that version (its other clauses, like `<3`, kept);
- the PR's description of it all to `audit.md`, with what can't be fixed: no fixed version yet, an
  upper bound that excludes the fix, a project archived or quarantined on the index.
"""

import json
import re
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

LOWER = {">=", ">", "~=", "==", "==="}  # the clauses a raised lower bound replaces


@dataclass
class Package:
    name: str
    version: str
    ids: list[str] = field(default_factory=list)
    fix: Version | None = None
    unfixed: list[str] = field(default_factory=list)  # advisories with no fixed version yet


def packages(audit: dict[str, object]) -> list[Package]:
    found: dict[str, Package] = {}
    vulnerabilities = audit.get("vulnerabilities")
    for item in vulnerabilities if isinstance(vulnerabilities, list) else []:
        dependency = item["dependency"]
        package = found.setdefault(
            canonicalize_name(dependency["name"]), Package(dependency["name"], dependency["version"])
        )
        ident = str(item.get("display_id") or item["id"])
        package.ids.append(ident)
        current = Version(package.version)
        fixes = sorted(v for v in (Version(f) for f in item.get("fix_versions") or []) if v > current)
        if not fixes:
            package.unfixed.append(ident)
        elif package.fix is None or fixes[0] > package.fix:
            package.fix = fixes[0]
    return sorted(found.values(), key=lambda p: p.name.lower())


def declared(pyproject: dict[str, Any]) -> set[str]:
    """The requirement strings pyproject.toml declares: dependencies, extras, dependency groups."""
    project = pyproject.get("project", {})
    lists = [project.get("dependencies", []), *project.get("optional-dependencies", {}).values()]
    lists += pyproject.get("dependency-groups", {}).values()
    return {item for items in lists for item in items if isinstance(item, str)}


def raise_bounds(text: str, vulnerable: Mapping[str, Package]) -> tuple[str, list[str], list[str]]:
    """pyproject.toml with each requirement that still allows a vulnerable version raised to its fix.

    Returns the new text, the requirements raised (`old` → `new`) and those whose other clauses
    exclude the fix. Requirements are edited where they are written, keeping the file's layout.
    """
    raised: list[str] = []
    blocked: list[str] = []
    strings = declared(tomllib.loads(text))

    def edit(match: re.Match[str]) -> str:
        written = match[2]
        if written not in strings:
            return match[0]
        requirement = Requirement(written)
        package = vulnerable.get(canonicalize_name(requirement.name))
        if package is None or package.fix is None:
            return match[0]
        if not requirement.specifier.contains(package.version, prereleases=True):
            return match[0]  # already excludes the vulnerable version
        kept = [str(c) for c in requirement.specifier if c.operator not in LOWER]
        specifier = SpecifierSet(",".join([f">={package.fix}", *kept]))
        if not specifier.contains(package.fix, prereleases=True):
            blocked.append(written)
            return match[0]
        requirement.specifier = specifier
        quote = match[1]
        new = str(requirement).replace(quote, "'" if quote == '"' else '"')  # markers quote their values
        raised.append(f"`{written}` → `{new}`")
        return f"{quote}{new}{quote}"

    return re.sub(r"""(["'])((?:(?!\1)[^\n])+)\1""", edit, text), raised, blocked


def main(audit_path: str, pyproject_path: str) -> None:
    audit = json.loads(Path(audit_path).read_text(encoding="utf-8") or "{}")
    found = packages(audit)
    pyproject = Path(pyproject_path)
    vulnerable: dict[str, Package] = {canonicalize_name(p.name): p for p in found}
    text, raised, blocked = raise_bounds(pyproject.read_text(encoding="utf-8"), vulnerable)
    pyproject.write_text(text, encoding="utf-8")
    upgrades = "".join(f"-P\n{p.name}>={p.fix}\n" for p in found if p.fix is not None)
    Path("upgrades.txt").write_text(upgrades, encoding="utf-8")
    lines: list[str] = []
    fixed = [p for p in found if p.fix is not None]
    if fixed:
        lines.append("- **Vulnerable dependencies**, moved to the first version that fixes them:")
        lines += [f"  - {p.name} {p.version} → {p.fix} ({', '.join(p.ids)})" for p in fixed]
    if raised:
        lines.append("- **Requirements raised** so they no longer allow the vulnerable versions:")
        lines += [f"  - {r}" for r in raised]
    if blocked:
        lines.append("- **Needs your call**: an upper bound excludes the fix:")
        lines += [f"  - `{b}`" for b in blocked]
    unfixed = [p for p in found if p.unfixed]
    if unfixed:
        lines.append("- **No fixed version yet**:")
        lines += [f"  - {p.name} {p.version} ({', '.join(p.unfixed)})" for p in unfixed]
    statuses = audit.get("adverse_statuses")
    if isinstance(statuses, list) and statuses:
        lines.append("- **Projects no longer maintained** (archived or quarantined on the index):")
        lines += [f"  - {_status(s)}" for s in statuses]
    Path("audit.md").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _status(item: object) -> str:
    if not isinstance(item, dict):
        return str(item)
    dependency = item.get("dependency")
    name = dependency.get("name") if isinstance(dependency, dict) else item.get("name")
    status = item.get("status") or item.get("kind") or ""
    return f"{name}: {status}".rstrip(": ")


if __name__ == "__main__":
    main(*sys.argv[1:3])
