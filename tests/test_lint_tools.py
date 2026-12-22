"""kixit and the CI's lint job read the project's tools the same way, whatever the project configures."""

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from kixit.recipes.python_lib import tools

CHECKS = Path(__file__).parents[1] / ".github/workflows/python-checks.yml"
BASE = '[project]\nname = "demo"\nversion = "0"\n'


def which_tools_script() -> str:
    """The Python the lint job's "Which tools" step runs, as written in it."""
    lines = CHECKS.read_text(encoding="utf-8").splitlines()
    step = next(i for i, line in enumerate(lines) if line.strip() == "- name: Which tools")
    start = next(i for i in range(step, len(lines)) if lines[i].strip() == "python3 - <<'EOF'")
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "EOF")
    return textwrap.dedent("\n".join(lines[start + 1 : end]))


def ci_choice(project: Path) -> tuple[str, str]:
    output = project / "output"
    subprocess.run(
        [sys.executable, "-c", which_tools_script()],
        cwd=project,
        env={"GITHUB_OUTPUT": str(output)},
        check=True,
        capture_output=True,
    )
    values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
    return values["format"], values["types"]


def ci_target(project: Path) -> str:
    ci_choice(project)
    values = dict(
        line.split("=", 1) for line in (project / "output").read_text(encoding="utf-8").splitlines()
    )
    return values["target"]


def kixit_choice(project: Path) -> tuple[str, str]:
    def read(name: str) -> str | None:
        path = project / name
        return path.read_text(encoding="utf-8") if path.is_file() else None

    found = tools.configured((project / "pyproject.toml").read_text(encoding="utf-8"), read)
    return tools.formatter(found), tools.type_checker(found)


PROJECTS: dict[str, tuple[str, dict[str, str], tuple[str, str]]] = {
    "nothing configured": ("", {}, ("ruff", "ty")),
    "ruff in pyproject": ("[tool.ruff]\nline-length = 100\n", {}, ("ruff", "ty")),
    "ruff.toml": ("", {"ruff.toml": "line-length = 100\n"}, ("ruff", "ty")),
    ".ruff.toml": ("", {".ruff.toml": ""}, ("ruff", "ty")),
    "black": ("[tool.black]\nline-length = 100\n", {}, ("black", "ty")),
    "mypy in pyproject": ("[tool.mypy]\nstrict = true\n", {}, ("ruff", "mypy")),
    "mypy.ini": ("", {"mypy.ini": "[mypy]\nstrict = True\n"}, ("ruff", "mypy")),
    ".mypy.ini": ("", {".mypy.ini": "[mypy]\n"}, ("ruff", "mypy")),
    "mypy in setup.cfg": (
        "",
        {"setup.cfg": "[metadata]\nname = demo\n\n[mypy]\nstrict = True\n"},
        ("ruff", "mypy"),
    ),
    "setup.cfg without mypy": ("", {"setup.cfg": "[metadata]\nname = demo\n"}, ("ruff", "ty")),
    "pyright in pyproject": ("[tool.pyright]\nstrict = ['src']\n", {}, ("ruff", "pyright")),
    "pyrightconfig.json": ("", {"pyrightconfig.json": "{}\n"}, ("ruff", "pyright")),
    "basedpyright": ("[tool.basedpyright]\n", {}, ("ruff", "basedpyright")),
    "ty in pyproject": ("[tool.ty]\n", {}, ("ruff", "ty")),
    "ty.toml": ("", {"ty.toml": ""}, ("ruff", "ty")),
    "mypy and ty: mypy first": ("[tool.ty]\n\n[tool.mypy]\n", {}, ("ruff", "mypy")),
    "black and mypy": ("[tool.black]\n\n[tool.mypy]\n", {}, ("black", "mypy")),
}


@pytest.mark.parametrize("name", PROJECTS)
def test_kixit_and_the_ci_pick_the_same_tools(tmp_path: Path, name: str) -> None:
    tables, others, expected = PROJECTS[name]
    (tmp_path / "pyproject.toml").write_text(BASE + tables, encoding="utf-8")
    for path, text in others.items():
        (tmp_path / path).write_text(text, encoding="utf-8")
    assert kixit_choice(tmp_path) == ci_choice(tmp_path) == expected


@pytest.mark.parametrize(
    ("tables", "missing"),
    [
        ("", ["ruff", "ty"]),
        ("[tool.ruff]\n", ["ty"]),
        ("[tool.mypy]\n", ["ruff"]),
        ("[tool.black]\n", ["ruff", "ty"]),  # black formats; ruff still lints
        ("[tool.ruff]\n\n[tool.pyright]\n", []),
    ],
)
def test_only_what_is_missing_is_added(tables: str, missing: list[str]) -> None:
    assert tools.missing_tables(tools.configured(BASE + tables, lambda _: None)) == missing


def test_added_tables_go_at_the_end_and_leave_the_rest_alone() -> None:
    text = '# my project\n[project]\nname = "demo"  # the name\n\n[tool.pytest.ini_options]\naddopts = "-q"\n'
    assert tools.with_tables(text, ["ruff", "ty"]) == text + "\n[tool.ruff]\n\n[tool.ty]\n"
    assert tools.with_tables(text.rstrip("\n"), ["ruff"]) == text + "\n[tool.ruff]\n"
    assert tools.with_tables(text, []) == text


@pytest.mark.parametrize(
    ("tables", "others", "target"),
    [
        # mypy checks nothing without files: the CI hands it the project
        ("[tool.mypy]\nstrict = true\n", {}, "."),
        ("[tool.mypy]\nfiles = ['src', 'tests']\n", {}, ""),
        ("", {"mypy.ini": "[mypy]\nfiles = src\n"}, ""),
        ("", {".mypy.ini": "[mypy]\nstrict = True\n"}, "."),
        ("", {"setup.cfg": "[mypy]\nfiles = src\n"}, ""),
        ("[tool.pyright]\n", {}, ""),
        ("", {}, ""),
    ],
)
def test_mypy_gets_the_project_only_when_its_configuration_names_no_files(
    tmp_path: Path, tables: str, others: dict[str, str], target: str
) -> None:
    (tmp_path / "pyproject.toml").write_text(BASE + tables, encoding="utf-8")
    for path, text in others.items():
        (tmp_path / path).write_text(text, encoding="utf-8")
    assert ci_target(tmp_path) == target
