"""python-lib completes what pyproject.toml is missing: asked for, written, and left alone afterwards."""

import subprocess
import tomllib
import zipfile
from datetime import date
from pathlib import Path

import pytest
from fakes import MemoryFiles
from test_setup import run

from kixit.adapters.files import LocalFiles
from kixit.recipes.python_lib import classifiers as cls
from kixit.recipes.python_lib import project

UV_INIT = """\
[project]
name = "demo"
version = "0.1.0"  # first
requires-python = ">=3.12"
dependencies = []

[build-system]
requires = ["uv_build>=0.8"]
build-backend = "uv_build"
"""


def table(files: MemoryFiles) -> dict[str, object]:
    return cls.project_table(files.files["pyproject.toml"])


def pythons(files: MemoryFiles) -> list[str]:
    return cls.pythons(cls.classifiers(files.files["pyproject.toml"]))


def second_run_changes_nothing(files: MemoryFiles) -> None:
    before = dict(files.files)
    planned = run(files)
    assert not planned.plan.file_changes
    assert files.files == before


def test_missing_pythons_are_asked_and_written() -> None:
    files = MemoryFiles({"pyproject.toml": UV_INIT})
    run(files, ["3.12", "3.13"], ["linux", "macos"], [], "")
    assert pythons(files) == ["3.12", "3.13"]
    text = files.files["pyproject.toml"]
    head, _ = UV_INIT.split("\n[build-system]")
    # comments and layout kept; the version from git tags (uv_build can't: hatchling)
    assert text.startswith(head.replace('version = "0.1.0"  # first\n', 'dynamic = ["version"]\n'))
    assert tomllib.loads(text)["build-system"]["build-backend"] == "hatchling.build"
    second_run_changes_nothing(files)


def test_default_pythons_are_those_requires_python_allows() -> None:
    files = MemoryFiles({"pyproject.toml": UV_INIT})
    run(files)
    assert pythons(files) == project.pythons(">=3.12", date.today())
    assert pythons(files)[0] == "3.12"


def test_declared_pythons_are_not_asked() -> None:
    files = MemoryFiles({"pyproject.toml": UV_INIT})
    run(files, ["3.12"])
    run(files, ["3.13"], customise=True)  # answers the systems question: unknown, so the default
    assert pythons(files) == ["3.12"]


@pytest.mark.parametrize(
    ("requires", "today", "expected"),
    [
        (None, date(2026, 12, 21), ["3.11", "3.12", "3.13", "3.14", "3.15"]),
        (None, date(2026, 10, 31), ["3.10", "3.11", "3.12", "3.13", "3.14"]),
        (">=3.13", date(2026, 12, 21), ["3.13", "3.14", "3.15"]),
        (">=3.13.4,<3.15", date(2026, 12, 21), ["3.13", "3.14"]),
        ("==3.12.*", date(2026, 12, 21), ["3.12"]),
        (">=3.16", date(2026, 12, 21), []),
        ("not a version", date(2026, 12, 21), []),
    ],
)
def test_offered_pythons(requires: str | None, today: date, expected: list[str]) -> None:
    assert project.pythons(requires, today) == expected


def test_missing_name_is_asked_until_valid_and_written() -> None:
    text = UV_INIT.replace('name = "demo"\nversion = "0.1.0"  # first\n', "").replace(
        "[project]", "[project]  # the library"
    )
    files = MemoryFiles({"pyproject.toml": text})
    planned = run(files, "not valid!", "good-name", ["3.12"], ["linux"], [], "")
    assert (table(files)["name"], table(files)["dynamic"]) == ("good-name", ["version"])
    assert "[project]  # the library\n" in files.files["pyproject.toml"]
    assert "good-name" in files.files[".github/workflows/release.yml"]
    assert planned.answers.choices["name"] == ("good-name",)
    second_run_changes_nothing(files)


@pytest.mark.parametrize("version", ['version = "3.2.1"', 'dynamic = ["version"]'])
def test_a_missing_name_keeps_the_version(version: str) -> None:
    files = MemoryFiles({"pyproject.toml": f"[project]\n{version}\n"})
    run(files)
    text = files.files["pyproject.toml"]
    assert table(files)["name"] == "my-project"  # the folder's name
    assert version in text
    assert "0.1.0" not in text


def built(root: Path) -> set[str]:
    subprocess.run(["uv", "build", "-q", "--wheel", "-o", "dist"], cwd=root, check=True)
    (wheel,) = (root / "dist").glob("*.whl")
    return {n for n in zipfile.ZipFile(wheel).namelist() if ".dist-info/" not in n and not n.endswith("/")}


@pytest.mark.parametrize(
    ("existing", "answers", "expected"),
    [
        ({}, [], {"my_library/__init__.py", "my_library/py.typed"}),
        ({"src/demo/__init__.py": "x = 1\n"}, [], {"demo/__init__.py"}),
        ({"demo/__init__.py": "x = 1\n", "tests/__init__.py": ""}, [], {"demo/__init__.py"}),
        ({"src/demo/__init__.py": "x = 1\n"}, ["another-name"], {"demo/__init__.py"}),
        (
            {
                "src/demo/__init__.py": "x = 1\n",
                "pyproject.toml": "# ours\n[tool.ruff]\nline-length = 100\n\n[tool.mypy]\nstrict = true\n",
                "README.md": "# Demo\n\nHello.\n",
                ".gitignore": "mine\n",
            },
            [],
            {"demo/__init__.py"},
        ),
    ],
    ids=["empty", "src package", "flat package", "another name", "tool tables only"],
)
def test_a_project_without_metadata_is_created_and_builds(
    tmp_path: Path, existing: dict[str, str], answers: list[object], expected: set[str]
) -> None:
    root = tmp_path / "My Library"
    local = LocalFiles(root)
    for path, text in existing.items():
        local.write(path, text)
    files = MemoryFiles({p: t for p in existing if (t := local.read(p)) is not None})
    files.name = local.name
    run(files, *answers)
    for path, text in files.files.items():
        local.write(path, text)
    assert built(root) == expected
    for path in ("src/demo/__init__.py", "demo/__init__.py", ".gitignore"):
        assert files.files.get(path, "") == existing.get(path, files.files.get(path, ""))
    if "pyproject.toml" in existing:
        assert existing["pyproject.toml"] in files.files["pyproject.toml"]
        assert "Hello." in files.files["README.md"]
    # requires-python and the classifiers agree
    assert table(files)["requires-python"] == f">={pythons(files)[0]}"
    second_run_changes_nothing(files)


# what `uv init --lib` writes before uv 0.8 (measured with 0.7.19)
OLD_UV_BACKEND = '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'


@pytest.mark.parametrize(
    ("existing", "answers", "expected"),
    [
        ({"src/demo/__init__.py": "x = 1\n"}, ["another-name"], {"demo/__init__.py"}),
        ({"demo/__init__.py": "x = 1\n", "tests/__init__.py": ""}, ["another-name"], {"demo/__init__.py"}),
        ({"src/demo/__init__.py": "x = 1\n"}, [], {"demo/__init__.py"}),
    ],
    ids=["another name", "flat package, another name", "src package"],
)
def test_a_project_created_by_an_older_uv_builds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    existing: dict[str, str],
    answers: list[object],
    expected: set[str],
) -> None:
    real = project._uv_init

    def older_uv(name: str) -> dict[str, str]:
        files = real(name)
        text = files["pyproject.toml"]
        files["pyproject.toml"] = text[: text.index("[build-system]")] + OLD_UV_BACKEND
        return files

    monkeypatch.setattr(project, "_uv_init", older_uv)
    root = tmp_path / "demo"
    local = LocalFiles(root)
    for path, text in existing.items():
        local.write(path, text)
    files = MemoryFiles(dict(existing))
    files.name = local.name
    run(files, *answers)
    for path, text in files.files.items():
        local.write(path, text)
    assert "[tool.uv.build-backend]" not in files.files["pyproject.toml"]  # hatchling ignores it
    assert built(root) == expected
    second_run_changes_nothing(files)


def test_an_existing_build_backend_is_kept() -> None:
    setuptools = '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n'
    files = MemoryFiles({"pyproject.toml": setuptools})
    run(files)
    build = tomllib.loads(files.files["pyproject.toml"])["build-system"]
    assert build == tomllib.loads(setuptools)["build-system"]


def test_the_pypi_steps_use_the_answered_name() -> None:
    from test_setup import RECIPE, REPO

    planned = run(MemoryFiles({}), "good-name")
    (step,) = RECIPE.next_steps(planned.inspection, planned.answers, REPO.slug)
    assert "good-name" in step.title
