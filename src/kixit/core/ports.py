"""What the domain needs from the outside world. Adapters implement these; core never imports them."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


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


class GitHub(Protocol):
    def login(self) -> str | None: ...

    def read_setting(self, repo: Repository, key: str) -> str: ...

    def apply_setting(self, repo: Repository, key: str) -> None: ...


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
