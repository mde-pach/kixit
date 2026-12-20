"""The project's linter, formatter and type checker, as its configuration says.

python-lib lints with ruff, formats with black when the project configures black (ruff otherwise),
and type checks with the first configured of mypy, pyright, basedpyright and ty. When no ruff or no
type checker is configured, the recipe adds the table ([tool.ruff], [tool.ty]) to pyproject.toml:
the project then says what its CI enforces. The CI reads the same configuration on every run
(python-checks.yml, "Which tools"); a test keeps both readings the same.
"""

import tomllib
from collections.abc import Callable

TYPE_CHECKERS = ("mypy", "pyright", "basedpyright", "ty")
# configuration files other than pyproject.toml, per tool
FILES = {
    "ruff": ("ruff.toml", ".ruff.toml"),
    "black": (),
    "mypy": ("mypy.ini", ".mypy.ini"),
    "pyright": ("pyrightconfig.json",),
    "basedpyright": (),
    "ty": ("ty.toml",),
}


def configured(pyproject: str, exists: Callable[[str], str | None]) -> set[str]:
    """The tools the project configures: a [tool.X] table, X's own file, or mypy's section of setup.cfg."""
    tables = tomllib.loads(pyproject).get("tool", {})
    found = {name for name in FILES if name in tables or any(exists(f) is not None for f in FILES[name])}
    setup_cfg = exists("setup.cfg")
    if setup_cfg is not None and any(line.strip() == "[mypy]" for line in setup_cfg.splitlines()):
        found.add("mypy")
    return found


def formatter(tools: set[str]) -> str:
    return "black" if "black" in tools else "ruff"


def type_checker(tools: set[str]) -> str:
    return next((t for t in TYPE_CHECKERS if t in tools), "ty")


def missing_tables(tools: set[str]) -> list[str]:
    """The tables the recipe adds: ruff and a type checker, when the project configures none."""
    wanted = []
    if "ruff" not in tools:
        wanted.append("ruff")
    if not tools & set(TYPE_CHECKERS):
        wanted.append("ty")
    return wanted


def with_tables(pyproject: str, names: list[str]) -> str:
    """pyproject.toml with an empty [tool.<name>] table appended for each name; the rest untouched."""
    if not names:
        return pyproject
    text = pyproject if pyproject.endswith("\n") or not pyproject else pyproject + "\n"
    return text + "".join(f"\n[tool.{name}]\n" for name in names)
