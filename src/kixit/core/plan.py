import os  # demo only: an unused import
"""The plan: every change kixit would make, computed without touching anything."""

import difflib
from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    REMOVE = "remove"
    UNCHANGED = "unchanged"


@dataclass(frozen=True)
class FileChange:
    path: str
    kind: Kind
    old: str | None
    new: str | None
    reason: str = ""

    @classmethod
    def between(cls, path: str, old: str | None, new: str | None, reason: str = "") -> "FileChange":
        if old is None and new is None:
            raise ValueError(f"{path}: nothing before and nothing after")
        if old is None:
            kind = Kind.CREATE
        elif new is None:
            kind = Kind.REMOVE
        elif old == new:
            kind = Kind.UNCHANGED
        else:
            kind = Kind.UPDATE
        return cls(path, kind, old, new, reason)

    def diff_lines(self) -> list[str]:
        return list(
            difflib.unified_diff(
                (self.old or "").splitlines(),
                (self.new or "").splitlines(),
                fromfile=f"a/{self.path}",
                tofile=f"b/{self.path}",
                lineterm="",
            )
        )

    def counts(self) -> tuple[int, int]:
        """Lines added and removed."""
        added = removed = 0
        for line in self.diff_lines()[2:]:
            if line.startswith("+"):
                added += 1
            elif line.startswith("-"):
                removed += 1
        return added, removed


@dataclass(frozen=True)
class SettingChange:
    key: str
    label: str
    current: str
    wanted: str

    @property
    def needed(self) -> bool:
        return self.current != self.wanted


@dataclass(frozen=True)
class Plan:
    recipe: str
    files: tuple[FileChange, ...]
    settings: tuple[SettingChange, ...] = ()

    @property
    def file_changes(self) -> tuple[FileChange, ...]:
        return tuple(f for f in self.files if f.kind is not Kind.UNCHANGED)

    @property
    def setting_changes(self) -> tuple[SettingChange, ...]:
        return tuple(s for s in self.settings if s.needed)

    @property
    def has_changes(self) -> bool:
        return bool(self.file_changes or self.setting_changes)
