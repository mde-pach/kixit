"""What pyproject.toml must say for a library to be built and tested, and how the recipe completes it.

A missing name or missing Python versions are asked for and written. A project without [project] is
created by `uv init --lib`, around the package and the tool configuration already there. Metadata kept
somewhere else (Poetry, setup.py…) is left alone: a second copy in [project] would contradict it.
"""

import os
import re
import subprocess
import tempfile
import tomllib
from collections.abc import Callable
from datetime import date
from pathlib import Path

from packaging.specifiers import InvalidSpecifier, SpecifierSet

from kixit.core.recipe import RecipeError

NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?")
OLDEST = 8  # Python 3.8, the oldest version offered
NOT_PACKAGES = ("doc", "docs", "example", "examples", "scripts", "test", "tests")


def kept_elsewhere(pyproject: str, read: Callable[[str], str | None]) -> str | None:
    """Where a project without [project] keeps its metadata, and what to do; None when nowhere."""
    tool = tomllib.loads(pyproject).get("tool", {})
    if "poetry" in tool:
        return "it's in [tool.poetry]: `uvx migrate-to-uv` moves it to [project], then run kixit again"
    if "metadata" in tool.get("flit", {}):
        return "it's in [tool.flit.metadata]: move it to [project], then run kixit again"
    if "workspace" in tool.get("uv", {}):
        return "this is the root of a uv workspace: run kixit in the library's own folder"
    if read("setup.py") is not None:
        return "it's in setup.py: move it to [project], then run kixit again"
    if "[metadata]" in (read("setup.cfg") or "").splitlines():
        return "it's in setup.cfg: move it to [project], then run kixit again"
    return None


def packages(glob: Callable[[str], list[str]]) -> list[str]:
    """Folders of the packages already there: src/*, else those at the root."""
    src = [p.removesuffix("/__init__.py") for p in glob("src/*/__init__.py") if p.count("/") == 2]
    flat = [p.removesuffix("/__init__.py") for p in glob("*/__init__.py") if p.count("/") == 1]
    return src or [p for p in flat if p not in NOT_PACKAGES]


def suggested_name(folder: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", folder.lower()).strip("-") or "library"


def pythons(requires: object, today: date) -> list[str]:
    """The released Pythons requires-python allows; without one, those CPython still supports."""
    # 3.N comes out in October 2011+N and is supported for five years (PEP 602)
    newest = today.year - 2011 - (today.month < 11)
    if not isinstance(requires, str):
        return [f"3.{n}" for n in range(newest - 4, newest + 1)]
    try:
        allowed = SpecifierSet(requires)
    except InvalidSpecifier:
        return []
    # the first and a late patch release: ">=3.12.4" allows 3.12
    return [
        f"3.{n}"
        for n in range(OLDEST, newest + 1)
        if any(allowed.contains(f"3.{n}.{patch}") for patch in (0, 99))
    ]


def with_name(text: str, name: str) -> str:
    """The name added on top of an existing [project] table, with a version when it has none."""
    project = tomllib.loads(text)["project"]
    lines = f'name = "{name}"\n'
    if "version" not in project and "version" not in project.get("dynamic", []):
        lines += 'version = "0.1.0"\n'
    new, count = re.subn(
        r"^\[project\][^\n]*\n?", lambda m: m[0].rstrip("\n") + "\n" + lines, text, count=1, flags=re.M
    )
    if not count:
        raise RecipeError("pyproject.toml has no [project] line to add the name under.")
    return new


def create(name: str, oldest: str, existing: str, package: str | None) -> dict[str, str]:
    """The files `uv init --lib` writes, with pyproject.toml built around what is already there."""
    files = _uv_init(name)
    text = re.sub(
        r"^requires-python = .*$", f'requires-python = ">={oldest}"', files["pyproject.toml"], flags=re.M
    )
    if "build-system" in tomllib.loads(existing):
        text = text[: text.index("[build-system]")].rstrip("\n") + "\n"
    elif package:
        text += _layout(text, name, package)
    files["pyproject.toml"] = f"{text}\n{existing}" if existing.strip() else text
    if package:
        files = {path: new for path, new in files.items() if not path.startswith("src/")}
    if not files["README.md"].strip():
        files["README.md"] = f"# {name}\n"
    return files


def _layout(text: str, name: str, package: str) -> str:
    """The backend expects src/<name>: say so when the package is elsewhere or named differently, in the
    table of the backend `uv init` chose (hatchling before uv 0.8, uv_build since)."""
    folder, _, module = package.rpartition("/")
    if 'build-backend = "hatchling.build"' in text:
        default = module == re.sub(r"[-.]+", "_", name.lower()) and folder in ("src", "")
        return "" if default else f'\n[tool.hatch.build.targets.wheel]\npackages = ["{package}"]\n'
    return _uv_build_layout(name, folder, module)


def _uv_build_layout(name: str, folder: str, module: str) -> str:
    lines = []
    if module != re.sub(r"[-.]+", "_", name.lower()):
        lines.append(f'module-name = "{module}"\n')
    if folder != "src":
        lines.append(f'module-root = "{folder}"\n')
    return "\n[tool.uv.build-backend]\n" + "".join(lines) if lines else ""


def _uv_init(name: str) -> dict[str, str]:
    """uv works in a temporary folder: the project only changes once the diffs are accepted."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp, "project")
        command = ["init", "--lib", "--name", name, "--no-workspace", "--no-pin-python", str(root)]
        try:
            # uvx says where its uv is
            done = subprocess.run(
                [os.environ.get("UV", "uv"), *command],
                capture_output=True,
                text=True,
                check=False,
                encoding="utf-8",
            )
        except OSError as error:
            raise RecipeError(f"uv is needed to create the project: {error}") from None
        if done.returncode:
            raise RecipeError(f"uv init failed: {done.stderr.strip()}")
        return {
            path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(root.rglob("*"))
            if path.is_file() and ".git" not in path.relative_to(root).parts
        }
