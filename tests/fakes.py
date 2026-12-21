"""In-memory stand-ins for the ports, so use cases run without disk, git, network or a terminal."""

import fnmatch
from collections.abc import Sequence

from kixit.core.ports import Choice, Repository


class MemoryFiles:
    def __init__(self, files: dict[str, str] | None = None) -> None:
        self.files = dict(files or {})
        self.name = "My Project"

    def read(self, path: str) -> str | None:
        return self.files.get(path)

    def write(self, path: str, text: str) -> None:
        self.files[path] = text

    def remove(self, path: str) -> None:
        self.files.pop(path, None)

    def glob(self, pattern: str) -> list[str]:
        return sorted(p for p in self.files if fnmatch.fnmatch(p, pattern))


class ScriptedPrompter:
    """Answers from a list, in order; a question with no scripted answer takes its default."""

    def __init__(self, *answers: object) -> None:
        self.answers = list(answers)
        self.asked: list[str] = []

    def _next(self, message: str, default: object) -> object:
        self.asked.append(message)
        return self.answers.pop(0) if self.answers else default

    def confirm(self, message: str, default: bool) -> bool:
        return bool(self._next(message, default))

    def select(self, message: str, choices: Sequence[Choice], default: str) -> str:
        return str(self._next(message, default))

    def checkbox(self, message: str, choices: Sequence[Choice]) -> list[str]:
        answer = self._next(message, [c.value for c in choices if c.checked])
        return [str(v) for v in answer] if isinstance(answer, list) else []

    def text(self, message: str, default: str) -> str:
        return str(self._next(message, default))


class FixedPins:
    def commit_for(self, version: str) -> str:
        return "a" * 40


class FakeGitHub:
    def __init__(self, settings: dict[str, str], failing: frozenset[str] = frozenset()) -> None:
        self.settings = settings
        self.failing = failing
        self.applied: list[str] = []

    def login(self) -> str | None:
        return "someone"

    def read_setting(self, repo: Repository, key: str) -> str:
        return self.settings.get(key, "missing")

    def apply_setting(self, repo: Repository, key: str) -> None:
        if key in self.failing:
            raise RuntimeError(f"HTTP 403 for {key}")
        self.applied.append(key)


class FakeIndex:
    def __init__(self, on_pypi: bool | None) -> None:
        self.on_pypi = on_pypi

    def exists(self, name: str) -> bool | None:
        return self.on_pypi
