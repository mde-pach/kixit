"""Read and edit the classifiers of pyproject.toml.

Classifiers are the source of truth for the Pythons and operating systems CI tests on.
Reading uses tomllib. Editing is a minimal text edit of the classifiers array, so the rest of
the file (comments, layout) is left exactly as it was.
"""

import re
import tomllib
from collections.abc import Iterable

OS_CLASSIFIERS = {
    "linux": "Operating System :: POSIX :: Linux",
    "windows": "Operating System :: Microsoft :: Windows",
    "macos": "Operating System :: MacOS",
}
OS_INDEPENDENT = "Operating System :: OS Independent"
ALL_OSES = ("linux", "windows", "macos")

_PY = re.compile(r"^Programming Language :: Python :: (3\.\d+)$")
_ARRAY = re.compile(r"^(?P<indent>[ \t]*)classifiers\s*=\s*\[(?P<body>.*?)\]", re.MULTILINE | re.DOTALL)
_ITEM = re.compile(r"""(["'])(?P<value>.*?)\1""")


def project_table(text: str) -> dict[str, object]:
    project = tomllib.loads(text).get("project", {})
    return project if isinstance(project, dict) else {}


def classifiers(text: str) -> list[str]:
    value = project_table(text).get("classifiers", [])
    return [c for c in value if isinstance(c, str)] if isinstance(value, list) else []


def pythons(items: Iterable[str]) -> list[str]:
    found = {m[1] for c in items if (m := _PY.match(c))}
    return sorted(found, key=lambda v: int(v.split(".")[1]))


def oses(items: Iterable[str]) -> list[str]:
    """Operating systems claimed by the classifiers. OS Independent claims all three."""
    items = list(items)
    if OS_INDEPENDENT in items:
        return list(ALL_OSES)
    return [os for os in ALL_OSES if any(c.startswith(OS_CLASSIFIERS[os]) for c in items)]


def with_pythons(text: str, wanted: Iterable[str]) -> str:
    """Return pyproject text with a classifier added for each Python of `wanted`."""
    new = [f"Programming Language :: Python :: {version}" for version in wanted]
    return _replace_array(text, [*classifiers(text), *new])


def with_oses(text: str, wanted: Iterable[str]) -> str:
    """Return pyproject text whose OS classifiers say exactly `wanted` (all three: OS Independent)."""
    wanted = [os for os in ALL_OSES if os in set(wanted)]
    new = [OS_INDEPENDENT] if len(wanted) == len(ALL_OSES) else [OS_CLASSIFIERS[os] for os in wanted]
    current = classifiers(text)
    is_os = [c.startswith("Operating System ::") for c in current]
    at = is_os.index(True) if any(is_os) else len(current)
    kept = [c for c, os_item in zip(current, is_os, strict=True) if not os_item]
    final = [*kept[:at], *new, *kept[at:]] if at <= len(kept) else [*kept, *new]
    if final == current:
        return text
    return _replace_array(text, final)


def _replace_array(text: str, items: list[str]) -> str:
    project_start = re.search(r"^\[project\][ \t]*(?:#.*)?$", text, re.MULTILINE)
    if project_start is None:
        raise ValueError("pyproject.toml has no [project] table")
    next_table = re.search(r"^\[", text[project_start.end() :], re.MULTILINE)
    end = project_start.end() + next_table.start() if next_table else len(text)
    section = text[project_start.end() : end]
    match = _ARRAY.search(section)
    if match is None:
        body = "".join(f'    "{c}",\n' for c in items)
        insert = f"classifiers = [\n{body}]\n"
        section = section.rstrip("\n") + "\n" + insert + ("\n" if next_table else "")
    else:
        indent = match["indent"]
        items_indent = _item_indent(match["body"]) or indent + "    "
        body = "".join(f'{items_indent}"{c}",\n' for c in items)
        section = (
            section[: match.start()] + f"{indent}classifiers = [\n{body}{indent}]" + section[match.end() :]
        )
    return text[: project_start.end()] + section + text[end:]


def _item_indent(body: str) -> str | None:
    for line in body.splitlines():
        if _ITEM.search(line):
            return line[: len(line) - len(line.lstrip())]
    return None
