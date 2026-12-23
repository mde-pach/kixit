"""A recipe that sets up the machine rather than a project: its own files, and settings not GitHub's."""

import json
from pathlib import Path

import pytest
from fakes import FakeSettings, ScriptedPrompter

from kixit.adapters.files import LocalFiles
from kixit.app import setup
from kixit.cli.main import execute
from kixit.core.ports import PackageIndex, ProjectFiles, Prompter
from kixit.core.recipe import Answers, Finding, Inspection, Level, NextStep, Scope, WantedSetting

SETTINGS = ".editor/settings.json"
RETIRED = ".editor/old.json"


class Editor:
    name = "editor"
    scope = Scope.MACHINE
    central: str | None = None

    def __init__(self, level: Level = Level.OK) -> None:
        self.level = level

    def owns(self, text: str) -> bool:
        return "ours" in text

    def inspect(self, files: ProjectFiles, index: PackageIndex | None) -> Inspection:
        return Inspection((Finding("Editor", "1.0", "", self.level),), {"settings": files.read(SETTINGS)})

    def previous_answers(self, files: ProjectFiles) -> Answers | None:
        return Answers() if files.read(SETTINGS) else None

    def ask(self, inspection: Inspection, previous: Answers, prompter: Prompter, customise: bool) -> Answers:
        return previous

    def render(
        self,
        inspection: Inspection,
        answers: Answers,
        pin: str,
        version: str,
        branch: str,
        slug: str | None,
    ) -> dict[str, str | None]:
        assert (pin, slug) == ("", None)
        kept = json.loads(str(inspection.facts["settings"] or "{}"))
        return {SETTINGS: json.dumps(kept | {"format": True}, indent=2) + "\n", RETIRED: None}

    def settings(self, inspection: Inspection) -> list[WantedSetting]:
        return [WantedSetting("linter", "linter", "1.2"), WantedSetting("formatter", "formatter", "3.4")]

    def next_steps(self, inspection: Inspection, answers: Answers, repo_slug: str | None) -> list[NextStep]:
        return []


def run(home: Path, tools: FakeSettings, recipe: Editor | None = None, *, dry_run: bool = False) -> int:
    ctx = setup.Context(LocalFiles(home), None, tools, None, ScriptedPrompter(), "0.1.0")
    return execute(
        recipe or Editor(), ctx, interactive=False, dry_run=dry_run, yes=not dry_run, customise=False
    )


def test_it_applies_files_and_tools_then_has_nothing_left(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".editor").mkdir()
    (tmp_path / SETTINGS).write_text('{"theme": "mine"}', encoding="utf-8")
    tools = FakeSettings({"linter": "1.1", "formatter": "3.4"})
    assert run(tmp_path, tools, dry_run=True) == 1
    assert tools.applied == []
    assert run(tmp_path, tools) == 0
    assert json.loads((tmp_path / SETTINGS).read_text(encoding="utf-8")) == {"theme": "mine", "format": True}
    assert tools.applied == ["linter"]
    out = capsys.readouterr().out
    assert "This machine" in out
    assert "pull request" not in out
    assert run(tmp_path, tools, dry_run=True) == 0


@pytest.mark.parametrize(("text", "left"), [("ours", False), ("someone else's", True)])
def test_only_a_file_the_recipe_wrote_is_removed(tmp_path: Path, text: str, left: bool) -> None:
    (tmp_path / ".editor").mkdir()
    (tmp_path / RETIRED).write_text(text, encoding="utf-8")
    assert run(tmp_path, FakeSettings({})) == 0
    assert (tmp_path / RETIRED).exists() is left


def test_a_blocked_machine_is_left_alone(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(tmp_path, FakeSettings({}), Editor(Level.BLOCK)) == 2
    assert list(tmp_path.iterdir()) == []
    assert "can't set up this machine" in capsys.readouterr().out


def test_settings_that_cant_be_applied_say_why(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tools = FakeSettings({}, refused="Quit the editor first.")
    assert run(tmp_path, tools) == 0
    assert tools.applied == []
    assert "Quit the editor first." in capsys.readouterr().out
