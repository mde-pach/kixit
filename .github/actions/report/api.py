"""The library's public API compared with griffe, for the report's API card. Informative only.

    python api.py OUT.json

Reads the git repository in the current folder:
- on a pull request (BASE_REF set, a git ref of the base branch's tip): what this pull request breaks;
- against the last v* tag: what breaks and what's added since the last release, so what the next
  version has to be (major, minor before 1.0, minor, patch).
The packages are the folders under src/ with an __init__.py, else those at the top level.
Writes {"packages", "pr": [breakage...], "release": {"tag", "breaks", "added", "next", "kind"}} or
{"error"}; never fails the report.
"""

import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import griffe
from packaging.version import InvalidVersion, Version

ANSI = re.compile(r"\x1b\[[0-9;]*m")
LOCATION = re.compile(r"^\S+:\d+: ")  # griffe's own path:line, replaced by the repository's
SKIP = {"tests", "test", "docs", "examples", "scripts", "benchmarks"}


def packages(root: Path) -> tuple[Path, list[str]]:
    """Where the packages are, and their names."""
    for search in (root / "src", root):
        if not search.is_dir():
            continue
        found = sorted(p.name for p in search.iterdir() if _package(p))
        if found:
            return search, found
    return root, []


def _package(folder: Path) -> bool:
    name = folder.name
    return (
        folder.is_dir()
        and (folder / "__init__.py").is_file()
        and name not in SKIP
        and not name.startswith(".")
    )


def last_tag() -> str:
    """The most recent v* tag reachable from HEAD ('' without one)."""
    done = subprocess.run(
        ["git", "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
    )
    return done.stdout.strip()


def breakages(name: str, ref: str, search: Path, root: Path) -> list[dict[str, Any]]:
    old = griffe.load_git(name, ref=ref, repo=root, search_paths=[search.relative_to(root) or "."])
    new = griffe.load(name, search_paths=[search])
    found = []
    for b in griffe.find_breaking_changes(old, new):
        text = ANSI.sub("", b.explain(style=griffe.ExplanationStyle.ONE_LINE)).strip()
        found.append({"text": LOCATION.sub("", text, count=1), "path": _path(b, search, root)})
    return found


def added(name: str, ref: str, search: Path, root: Path) -> list[str]:
    try:
        old = griffe.load_git(name, ref=ref, repo=root, search_paths=[search.relative_to(root) or "."])
        before = set(_public(old))
    except (ImportError, griffe.GitError):
        before = set()  # the package didn't exist at that tag: everything is new
    new = griffe.load(name, search_paths=[search])
    return sorted(set(_public(new)) - before)


def _public(obj: Any) -> Iterator[str]:
    for member in obj.members.values():
        try:
            if not member.is_public or member.name.startswith("_"):
                continue
            yield member.path
            if not member.is_alias and (member.is_module or member.is_class):
                yield from _public(member)
        except (griffe.AliasResolutionError, griffe.CyclicAliasError):
            continue


def _path(breakage: Any, search: Path, root: Path) -> str:
    """The file in the repository, with the line when the object is still there (a removed one's line
    is the old commit's, read from griffe's temporary copy of it)."""
    obj = breakage.obj
    try:
        path = (search.relative_to(root) / obj.relative_package_filepath).as_posix()
        removed = not Path(obj.filepath).resolve().is_relative_to(root.resolve())
    except (ValueError, AttributeError):
        return ""
    return path if removed or not obj.lineno else f"{path}:{obj.lineno}"


def next_version(tag: str, breaks: bool, additions: bool) -> tuple[str, str]:
    """The next version and the kind of change, from the last tag."""
    try:
        last = Version(tag.removeprefix("v"))
    except InvalidVersion:
        return "", ""
    major, minor, patch = (*last.release, 0, 0)[:3]
    if breaks and major >= 1:
        return f"v{major + 1}.0.0", "major"
    if breaks:
        return f"v0.{minor + 1}.0", "minor before 1.0"
    if additions:
        return f"v{major}.{minor + 1}.0", "minor"
    return f"v{major}.{minor}.{patch + 1}", "patch"


def main(out: str) -> None:
    root = Path.cwd()
    search, names = packages(root)
    result: dict[str, Any] = {"packages": names}
    try:
        base = os.environ.get("BASE_REF", "")
        if base:
            result["pr"] = [b for n in names for b in _safe_breakages(n, base, search, root)]
        tag = last_tag()
        if tag:
            breaks = [b for n in names for b in _safe_breakages(n, tag, search, root)]
            new = [a for n in names for a in added(n, tag, search, root)]
            version, kind = next_version(tag, bool(breaks), bool(new))
            result["release"] = {"tag": tag, "breaks": breaks, "added": new, "next": version, "kind": kind}
    except Exception as error:  # informative only: the report says it couldn't read the API
        result["error"] = f"{type(error).__name__}: {error}"
    Path(out).write_text(json.dumps(result), encoding="utf-8")


def _safe_breakages(name: str, ref: str, search: Path, root: Path) -> list[dict[str, Any]]:
    try:
        return breakages(name, ref, search, root)
    except (ImportError, griffe.GitError):
        return []  # the package didn't exist at that ref: nothing of it can break


if __name__ == "__main__":
    main(sys.argv[1])
