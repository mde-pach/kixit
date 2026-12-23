"""The contract a recipe fulfils. The app runs any recipe through the same steps."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from kixit.core.ports import PackageIndex, ProjectFiles, Prompter


class RecipeError(RuntimeError):
    """The recipe can't go on; the message says why. Nothing has been written."""


class Scope(StrEnum):
    PROJECT = "project"
    """Files of the project kixit runs in, and its repository's settings."""
    MACHINE = "machine"
    """The user's own files and tools, whatever the folder kixit runs in."""


class Level(StrEnum):
    OK = "ok"
    NOTE = "note"
    WARN = "warn"
    BLOCK = "block"


@dataclass(frozen=True)
class Finding:
    """One thing kixit read from the project, shown before the plan so the plan is explained."""

    label: str
    value: str
    detail: str = ""
    level: Level = Level.OK


@dataclass(frozen=True)
class Inspection:
    findings: tuple[Finding, ...]
    facts: Mapping[str, object] = field(default_factory=dict)

    @property
    def blocked(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.level is Level.BLOCK)


@dataclass(frozen=True)
class Answers:
    """The project's own choices.

    `inputs` are kept in the answers block of ci.yml as workflow inputs. `choices` are one-off
    decisions that turn into edits elsewhere (e.g. OS classifiers, workflows to remove).
    """

    inputs: Mapping[str, str] = field(default_factory=dict)
    choices: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class WantedSetting:
    key: str
    label: str
    wanted: str


@dataclass(frozen=True)
class NextStep:
    title: str
    lines: tuple[str, ...]


class Recipe(Protocol):
    name: str
    scope: Scope
    central: str | None
    """The repository holding the central workflows this recipe's files call; None when they call none."""

    def owns(self, text: str) -> bool:
        """Whether this recipe wrote the file: only then may it remove it without asking."""
        ...

    def inspect(self, files: ProjectFiles, index: PackageIndex | None) -> Inspection: ...

    def previous_answers(self, files: ProjectFiles) -> Answers | None:
        """Answers kept from an earlier run, or None when the recipe was never set up here."""
        ...

    def ask(self, inspection: Inspection, previous: Answers, prompter: Prompter, customise: bool) -> Answers:
        """Ask only what can't be read from the project. With customise=False, keep previous answers."""
        ...

    def render(
        self,
        inspection: Inspection,
        answers: Answers,
        pin: str,
        version: str,
        branch: str,
        slug: str | None,
    ) -> dict[str, str | None]:
        """Path → full text of each owned file (None: the file must not exist).

        pin: the commit of the central workflows, empty without `central`. slug: owner/name on GitHub.
        """
        ...

    def settings(self, inspection: Inspection) -> list[WantedSetting]: ...

    def next_steps(
        self, inspection: Inspection, answers: Answers, repo_slug: str | None
    ) -> list[NextStep]: ...
