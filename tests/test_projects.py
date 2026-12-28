"""python-lib on a clean project and on an existing one, file by file.

A clean project has only a minimal pyproject.toml. An existing one has what real projects carry: a
README with its own badges and text, a pyproject.toml with comments and other tool sections, its own
workflows and Dependabot entries, docs, a changelog, a license. For each file the recipe touches, the
tests say what it writes and what it must leave exactly as it was; and a second run changes nothing.
"""

from collections.abc import Callable

import pytest
import yaml
from conftest import pyproject
from fakes import MemoryFiles
from test_setup import DEFAULTS, kinds, run

from kixit.core.plan import Kind
from kixit.recipes.python_lib import classifiers as cls
from kixit.recipes.python_lib.recipe import OWNED
from kixit.recipes.python_lib.versioning import from_tags

WORKFLOWS = {OWNED["ci"], OWNED["release"], OWNED["upkeep"]}

EXISTING_PYPROJECT = """\
# the demo library
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "demo"
version = "1.0.0"  # bumped by hand
requires-python = ">=3.12"
classifiers = [
    "Development Status :: 4 - Beta",
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
    "Operating System :: OS Independent",
    "Typing :: Typed",
]

[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I"]

[tool.mypy]
strict = true

[tool.pytest.ini_options]
addopts = "-ra"
"""

EXISTING_README = """\
# demo

![ty](https://img.shields.io/badge/ty-0.0.41-green) [![Docs](https://example.org/docs.svg)](https://example.org)

A demo library.

## Install

    pip install demo
"""

OWN_DEPENDABOT = """\
version: 2
updates:
  # the library's own dependencies
  - package-ecosystem: pip
    directory: /
    schedule:
      interval: daily
  - package-ecosystem: github-actions
    directory: /
    schedule:
      interval: monthly
  - package-ecosystem: docker
    directory: /docker
    schedule:
      interval: weekly
"""

UNTOUCHED = {
    "LICENSE": "MIT License\n",
    "CHANGELOG.md": "# Changelog\n\n## 1.0.0\n\n- First.\n",
    "zensical.toml": '[project]\nsite_name = "demo"\n',
    "src/demo/__init__.py": '"""demo."""\n',
    "README.rst": "demo\n====\n",
    ".github/workflows/lint-docs.yml": "name: lint docs\non: push\njobs: {}\n",
    ".github/CODEOWNERS": "* @someone\n",
}


def clean() -> MemoryFiles:
    return MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})


def existing() -> MemoryFiles:
    return MemoryFiles(
        {
            "pyproject.toml": EXISTING_PYPROJECT,
            "README.md": EXISTING_README,
            ".github/dependabot.yml": OWN_DEPENDABOT,
            **UNTOUCHED,
        }
    )


# ---- both kinds of project ---------------------------------------------------------------------


@pytest.mark.parametrize("project", [clean, existing])
def test_a_second_run_changes_nothing(project: Callable[[], MemoryFiles]) -> None:
    files = project()
    run(files, *DEFAULTS)
    after_first = dict(files.files)
    assert kinds(run(files)) == {}
    assert files.files == after_first


@pytest.mark.parametrize("project", [clean, existing])
def test_the_workflows_are_written(project: Callable[[], MemoryFiles]) -> None:
    files = project()
    run(files, *DEFAULTS)
    assert set(files.files) >= WORKFLOWS


# ---- a clean project ---------------------------------------------------------------------------


def test_clean_pyproject_gets_the_linter_and_type_checker_tables_only() -> None:
    files = clean()
    run(files, *DEFAULTS)
    expected = pyproject(cls.OS_INDEPENDENT) + "\n[tool.ruff]\n\n[tool.ty]\n"
    assert files.files["pyproject.toml"] == from_tags(expected)


def test_clean_project_gets_no_readme() -> None:
    files = clean()
    run(files, *DEFAULTS)
    assert "README.md" not in files.files


def test_clean_project_gets_kixit_dependabot_alone() -> None:
    files = clean()
    run(files, *DEFAULTS)
    config = yaml.safe_load(files.files[".github/dependabot.yml"])
    assert [u["package-ecosystem"] for u in config["updates"]] == ["github-actions"]


# ---- an existing project -----------------------------------------------------------------------


def test_existing_files_kixit_does_not_write_are_left_exactly_as_they_were() -> None:
    files = existing()
    run(files, *DEFAULTS)
    assert {path: files.files[path] for path in UNTOUCHED} == UNTOUCHED


def test_existing_pyproject_with_its_tools_configured_is_left_alone() -> None:
    # only the version moves to git tags
    files = existing()
    run(files, *DEFAULTS)
    assert files.files["pyproject.toml"] == from_tags(EXISTING_PYPROJECT)


def test_existing_pyproject_missing_a_type_checker_gets_only_that_table_at_the_end() -> None:
    text = EXISTING_PYPROJECT.replace("[tool.mypy]\nstrict = true\n\n", "")
    files = MemoryFiles({"pyproject.toml": text})
    run(files, *DEFAULTS)
    assert files.files["pyproject.toml"] == from_tags(text + "\n[tool.ty]\n")


def test_existing_pyproject_choosing_oses_changes_only_the_os_classifier() -> None:
    files = existing()
    run(files, ["linux", "macos"], [], "", customise=True)
    expected = EXISTING_PYPROJECT.replace(
        '    "Operating System :: OS Independent",\n',
        '    "Operating System :: POSIX :: Linux",\n    "Operating System :: MacOS",\n',
    )
    assert files.files["pyproject.toml"] == from_tags(expected)


def test_existing_readme_gets_the_badges_and_keeps_the_rest() -> None:
    files = existing()
    run(files, *DEFAULTS)
    readme = files.files["README.md"]
    badges = [
        "[![CI](https://github.com/someone/demo/actions/workflows/ci.yml/badge.svg)]"
        "(https://github.com/someone/demo/actions/workflows/ci.yml)",
        "![Python](https://img.shields.io/badge/python-3.12%20to%203.13-blue)",
        "![OS](https://img.shields.io/badge/os-linux%20%7C%20windows%20%7C%20macos-blue)",
        "![License](https://img.shields.io/github/license/someone/demo)",
    ]
    assert readme == EXISTING_README.replace("# demo\n\n", "# demo\n\n" + "\n".join(badges) + "\n\n", 1)


def test_existing_dependabot_keeps_the_project_entries() -> None:
    files = existing()
    run(files, *DEFAULTS)
    config = yaml.safe_load(files.files[".github/dependabot.yml"])
    entries = [(u["package-ecosystem"], u["directory"]) for u in config["updates"]]
    # kixit's github-actions entry replaces the project's one for the same folder; the others stay
    assert entries == [("github-actions", "/"), ("pip", "/"), ("docker", "/docker")]
    pip = config["updates"][1]
    assert pip["schedule"] == {"interval": "daily"}


def test_existing_dependabot_with_other_settings_keeps_them() -> None:
    own = OWN_DEPENDABOT + "registries:\n  pypi:\n    type: python-index\n    url: https://pypi.example.org\n"
    files = existing()
    files.write(".github/dependabot.yml", own)
    run(files, *DEFAULTS)
    config = yaml.safe_load(files.files[".github/dependabot.yml"])
    assert config["registries"] == {"pypi": {"type": "python-index", "url": "https://pypi.example.org"}}


def test_foreign_workflows_are_kept_and_named() -> None:
    files = existing()
    planned = run(files, *DEFAULTS)
    assert files.files[".github/workflows/lint-docs.yml"] == UNTOUCHED[".github/workflows/lint-docs.yml"]
    assert ".github/workflows/lint-docs.yml" not in kinds(planned)
    assert any(f.label == "Existing CI" for f in planned.inspection.findings)


def test_an_existing_ci_yml_at_kixit_path_is_replaced_and_said_so() -> None:
    files = existing()
    files.write(OWNED["ci"], "name: CI\non: push\njobs: {}\n")
    planned = run(files, *DEFAULTS)
    change = next(c for c in planned.plan.file_changes if c.path == OWNED["ci"])
    assert (change.kind, change.reason) == (Kind.UPDATE, "replaces a file kixit didn't write")
