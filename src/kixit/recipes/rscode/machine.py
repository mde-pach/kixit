"""The machine the recipe sets up: its system, and where things are on it."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class System(StrEnum):
    """As mise names them."""

    MACOS = "macos"
    LINUX = "linux"
    WINDOWS = "windows"


@dataclass(frozen=True)
class Editor:
    """An installed rscode."""

    version: str
    program: Path
    cli: Path
    bun: Path


@dataclass(frozen=True)
class Shell:
    name: str
    startup: Path
    """The file the line that puts mise's tools on PATH goes in."""
    also: tuple[Path, ...] = ()
    """Other startup files where the user may already have activated mise."""


@dataclass(frozen=True)
class Machine:
    system: System
    data: Path
    """rscode's data folder, with the user settings."""
    extensions: Path
    mise_config: Path
    shims: Path
    """Where mise puts the programs that stand for its tools."""
    tool_config: Path
    """Where command-line tools look for their user-level configuration."""
    editor: Editor | None = None
    mise: str | None = None
    """mise's program, as a shell can call it."""
    shell: Shell | None = None

    @property
    def settings(self) -> str:
        return str(self.data / "User" / "settings.json")

    def shim(self, tool: str) -> str:
        return str(self.shims / (f"{tool}.exe" if self.system is System.WINDOWS else tool))
