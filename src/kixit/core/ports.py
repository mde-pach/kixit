"""What the domain needs from the outside world. Adapters implement these; core never imports them."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from kixit.core.plan import SettingChange


class ProjectFiles(Protocol):
    """Files of the project kixit runs in, addressed by POSIX paths relative to its root."""

    @property
    def name(self) -> str:
        """The project folder's name."""
        ...

    def read(self, path: str) -> str | None: ...

    def write(self, path: str, text: str) -> None: ...

    def remove(self, path: str) -> None: ...

    def glob(self, pattern: str) -> list[str]: ...


@dataclass(frozen=True)
class Repository:
    owner: str
    name: str
    default_branch: str

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.name}"


class Git(Protocol):
    def repository(self) -> Repository | None: ...


class SettingsError(RuntimeError):
    """The settings can't be read or applied; the message says why."""


class SettingsStop(SettingsError):
    """The settings after this one need it: they aren't tried."""


class Settings(Protocol):
    """What a recipe sets that isn't a file: a repository's GitHub settings, the tools of a machine."""

    title: str
    """What they are, e.g. "GitHub settings"."""
    where: str
    """What they belong to, e.g. the repository."""

    def read(self, key: str) -> str: ...

    def question(self, count: int) -> str:
        """What to ask before applying that many. Raises SettingsError when none could be applied."""
        ...

    def apply(self, change: SettingChange) -> None: ...


class PackageIndex(Protocol):
    def exists(self, name: str) -> bool | None:
        """Whether a project of that name is on the index; None when it couldn't be checked."""
        ...


class Pins(Protocol):
    def commit_for(self, version: str) -> str:
        """The commit of kixit's own repository that a given kixit version's workflows live at."""
        ...


@dataclass(frozen=True)
class Choice:
    value: str
    label: str
    checked: bool = False


class Prompter(Protocol):
    def confirm(self, message: str, default: bool) -> bool: ...

    def select(self, message: str, choices: Sequence[Choice], default: str) -> str: ...

    def checkbox(self, message: str, choices: Sequence[Choice]) -> list[str]: ...

    def text(self, message: str, default: str) -> str: ...
