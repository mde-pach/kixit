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
    """rscode, or where it goes when it isn't installed yet."""

    version: str | None
    """None: not installed."""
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
    editor: Editor
    mise: str
    """mise's program, as a shell can call it."""
    has_mise: bool = True
    git: Path | None = None  # Windows: its folder, there or to come, when a terminal doesn't find it
    """The folder Git goes in on Windows, or is in when kixit installed it."""
    missing: tuple[str, ...] = ()
    """Git, and on Linux what the sandbox of local fixes runs: the system's own packages it doesn't have."""
    shell: Shell | None = None

    @property
    def settings(self) -> str:
        return str(self.data / "User" / "settings.json")

    @property
    def path(self) -> tuple[Path, ...]:
        """The folders the user's PATH needs on Windows. mise's shims call mise."""
        mise = Path(self.mise)
        return (
            self.shims,
            *([mise.parent] if mise.is_absolute() else []),
            *([self.git / "cmd"] if self.git else []),
        )

    def shim(self, tool: str) -> str:
        return str(self.shims / (f"{tool}.exe" if self.system is System.WINDOWS else tool))
