"""The commands end to end on a real directory, without a terminal, GitHub or network."""

import subprocess
from pathlib import Path

import pytest
from conftest import pyproject
from fakes import ScriptedPrompter

from kixit.cli.main import _review, app
from kixit.core.plan import FileChange, Plan
from kixit.recipes.python_lib import classifiers as cls


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("KIXIT_PIN", "b" * 40)
    (tmp_path / "pyproject.toml").write_text(pyproject(cls.OS_INDEPENDENT), encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    return tmp_path


def kixit(*args: str) -> object:
    return app(list(args), exit_on_error=False, result_action="return_value")


def test_dry_run_reports_changes_with_exit_1(project: Path) -> None:
    assert kixit("python-lib", "--dry-run", "--path", str(project)) == 1
    assert not (project / ".github").exists()


def test_without_a_terminal_it_refuses_to_apply(project: Path) -> None:
    assert kixit("python-lib", "--path", str(project)) == 2
    assert not (project / ".github").exists()


def test_yes_applies_then_reapplying_is_clean(project: Path) -> None:
    assert kixit("python-lib", "--yes", "--path", str(project)) == 0
    assert (project / ".github/workflows/ci.yml").is_file()
    assert kixit("python-lib", "--dry-run", "--path", str(project)) == 0


def test_blocked_project_exits_2_and_writes_nothing(tmp_path: Path) -> None:
    poetry = "[tool.poetry]\nname = 'x'\n"
    (tmp_path / "pyproject.toml").write_text(poetry, encoding="utf-8")
    assert kixit("python-lib", "--yes", "--path", str(tmp_path)) == 2
    assert [p.name for p in tmp_path.iterdir()] == ["pyproject.toml"]
    assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == poetry


def test_an_empty_folder_becomes_a_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KIXIT_PIN", "b" * 40)
    project = tmp_path / "My Library"
    project.mkdir()
    assert kixit("python-lib", "--dry-run", "--path", str(project)) == 1
    assert list(project.iterdir()) == []
    assert kixit("python-lib", "--yes", "--path", str(project)) == 0
    assert (project / "src/my_library/__init__.py").is_file()
    assert kixit("python-lib", "--dry-run", "--path", str(project)) == 0


def test_a_failing_uv_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("KIXIT_PIN", "b" * 40)
    monkeypatch.setenv("UV", str(tmp_path / "missing"))
    project = tmp_path / "demo"
    project.mkdir()
    assert kixit("python-lib", "--yes", "--path", str(project)) == 2
    assert "uv is needed" in capsys.readouterr().out
    assert list(project.iterdir()) == []


def test_bare_kixit_lists_the_recipes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert kixit("--path", str(tmp_path)) == 0
    assert "uvx kixit python-lib" in capsys.readouterr().out


def _plan() -> Plan:
    changes = tuple(FileChange.between(f"f{i}.yml", None, f"a: {i}\n") for i in range(3))
    return Plan("python-lib", changes, ())


def test_review_pages_every_diff_before_offering_apply() -> None:
    prompter = ScriptedPrompter("next", "back", "next", "next", "apply")
    assert _review(_plan(), prompter)
    assert len(prompter.asked) == 5


def test_review_cancel() -> None:
    assert not _review(_plan(), ScriptedPrompter("next", "cancel"))


def test_review_default_is_never_apply_before_the_last_file() -> None:
    # Pressing enter on every screen walks forward; apply is only the default on the last one.
    prompter = ScriptedPrompter()
    assert _review(_plan(), prompter)
    assert len(prompter.asked) == 3
