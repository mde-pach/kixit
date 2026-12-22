"""The version from git tags: a v1.2.0 tag builds 1.2.0, the commits after it 1.2.1.devN+g<hash>.

hatchling with hatch-vcs reads it at build time, so nothing in the repository holds it, and
`[tool.uv] cache-keys` makes `uv sync` / `uv run` rebuild the project after each commit or tag, so
the installed dev version follows. uv_build can't take a version from tags (astral-sh/uv#14561):
a uv_build project moves to hatchling, its layout settings translated.
"""

import re
import tomllib
from typing import Any

BACKENDS = ("uv_build", "hatchling.build")
HATCH_VERSION = """\
[tool.hatch.version]
source = "vcs"
# outside a git repository (no tag to read)
fallback-version = "0.0.0"
"""
CACHE_KEYS = 'cache-keys = [{file = "pyproject.toml"}, {git = {commit = true, tags = true}}]'


def supported(text: str) -> bool:
    """A build backend this can move to tag versions: uv_build or hatchling."""
    return _build(tomllib.loads(text)).get("build-backend") in BACKENDS


def from_tags(text: str) -> str:
    """pyproject.toml with its version taken from git tags (unchanged when it already is)."""
    data = tomllib.loads(text)
    if not supported(text):
        return text
    if _build(data)["build-backend"] == "uv_build":
        text = _from_uv_build(text, data)
    else:
        text = _require_hatch_vcs(text, data)
    text = _dynamic(text, data)
    tool = data.get("tool", {})
    if "version" not in tool.get("hatch", {}):
        text = _append(text, HATCH_VERSION)
    uv = tool.get("uv", {})
    if "cache-keys" not in uv:
        if "uv" in tool and re.search(r"^\[tool\.uv\]\s*$", text, flags=re.M):
            text = re.sub(
                r"^\[tool\.uv\][ \t]*\n", lambda m: m[0] + CACHE_KEYS + "\n", text, count=1, flags=re.M
            )
        else:
            text = _append(
                text, f"[tool.uv]\n# rebuild the dev version after each commit or tag\n{CACHE_KEYS}\n"
            )
    return text


def _build(data: dict[str, Any]) -> dict[str, Any]:
    build = data.get("build-system", {})
    return build if isinstance(build, dict) else {}


def _from_uv_build(text: str, data: dict[str, Any]) -> str:
    text = _table(
        text,
        "build-system",
        '[build-system]\nrequires = ["hatchling", "hatch-vcs"]\nbuild-backend = "hatchling.build"\n',
    )
    layout = data.get("tool", {}).get("uv", {}).get("build-backend", {})
    if not layout:
        return text
    text = _table(text, "tool.uv.build-backend", "")
    name = str(data.get("project", {}).get("name", ""))
    module = layout.get("module-name", re.sub(r"[-.]+", "_", name.lower()))
    root = str(layout.get("module-root", "src")).strip("/")
    path = f"{root}/{module}" if root else str(module)
    return _append(text, f'[tool.hatch.build.targets.wheel]\npackages = ["{path}"]\n')


def _require_hatch_vcs(text: str, data: dict[str, Any]) -> str:
    requires = _build(data).get("requires", [])
    if any(re.match(r"hatch-vcs\b", r) for r in requires):
        return text
    new = "requires = [" + ", ".join(f'"{r}"' for r in [*requires, "hatch-vcs"]) + "]"
    return _in_table(text, "build-system", r"^requires\s*=\s*\[[^\]]*\]", new)


def _dynamic(text: str, data: dict[str, Any]) -> str:
    project = data.get("project", {})
    if "version" in project.get("dynamic", []):
        return text
    text = _in_table(text, "project", r'^version\s*=\s*["\'][^"\'\n]*["\'][ \t]*(#[^\n]*)?\n', "")
    if "dynamic" in project:
        items = ", ".join(f'"{d}"' for d in [*project["dynamic"], "version"])
        return _in_table(text, "project", r"^dynamic\s*=\s*\[[^\]]*\]", f"dynamic = [{items}]")
    return re.sub(
        r"^(\[project\][ \t]*(?:#[^\n]*)?\n(?:name\s*=[^\n]*\n)?)",
        lambda m: m[1] + 'dynamic = ["version"]\n',
        text,
        count=1,
        flags=re.M,
    )


def _bounds(text: str, table: str) -> tuple[int, int] | None:
    """Where a table's header starts and its body ends (the next header, or the end)."""
    header = re.search(rf"^\[{re.escape(table)}\][ \t]*(#[^\n]*)?$", text, flags=re.M)
    if header is None:
        return None
    following = re.search(r"^\[", text[header.end() :], flags=re.M)
    if following is None:
        return header.start(), len(text)
    # comments right above the next header are that table's
    body = text[header.end() : header.end() + following.start()]
    lead = re.search(r"(?:^#[^\n]*\n)+\Z", body, flags=re.M)
    return header.start(), header.end() + (lead.start() if lead else len(body))


def _in_table(text: str, table: str, pattern: str, new: str) -> str:
    """A pattern replaced inside one table only."""
    found = _bounds(text, table)
    if found is None:
        return text
    start, end = found
    body = re.sub(pattern, lambda _: new, text[start:end], count=1, flags=re.M | re.S)
    return text[:start] + body + text[end:]


def _table(text: str, table: str, new: str) -> str:
    """A whole table replaced (or removed with ''), keeping one blank line before the next."""
    found = _bounds(text, table)
    if found is None:
        return text
    start, end = found
    rest = text[end:]
    return text[:start] + (new + ("\n" if rest else "") if new else "") + rest


def _append(text: str, table: str) -> str:
    return text.rstrip("\n") + "\n\n" + table


def dynamic(text: str) -> bool:
    """pyproject.toml whose version the build backend computes."""
    project = tomllib.loads(text).get("project", {}) if text else {}
    return "version" in project.get("dynamic", [])


def lock_without_version(lock: str, name: str) -> str:
    """uv.lock without the project's own version, as uv writes it for a dynamic version."""
    wanted = re.sub(r"[-_.]+", "-", name).lower()

    def drop(match: re.Match[str]) -> str:
        block = match[0]
        if re.search(rf'^name = "{re.escape(wanted)}"$', block, flags=re.M) and re.search(
            r'^source = \{ (?:editable|virtual) = "\." \}$', block, flags=re.M
        ):
            return re.sub(r'^version = "[^"]*"\n', "", block, count=1, flags=re.M)
        return block

    return re.sub(r"^\[\[package\]\]\n(?:(?!\n\n)[\s\S])*", drop, lock, flags=re.M)
