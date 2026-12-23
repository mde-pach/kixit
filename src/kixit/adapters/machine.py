"""The user's machine: its files, and where rscode, mise and the shell keep theirs."""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from kixit.recipes.rscode.machine import Editor, Machine, Shell, System
from kixit.recipes.rscode.recipe import MARK


class MachineFiles:
    """The user's files, by absolute path. No git keeps them: before the first change of one, it is
    copied next to it as `<name>.bak`."""

    name = "this machine"

    def read(self, path: str) -> str | None:
        full = Path(path)
        return full.read_text(encoding="utf-8") if full.is_file() else None

    def write(self, path: str, text: str) -> None:
        full = Path(path).resolve()  # a link to the user's dotfiles stays a link
        full.parent.mkdir(parents=True, exist_ok=True)
        backup = full.with_name(f"{full.name}.bak")
        if full.is_file() and not backup.exists() and MARK not in full.read_text(encoding="utf-8"):
            shutil.copy2(full, backup)
        full.write_text(text, encoding="utf-8", newline="\n")

    def remove(self, path: str) -> None:
        Path(path).unlink(missing_ok=True)

    def glob(self, pattern: str) -> list[str]:
        return sorted(str(p) for p in Path.home().glob(pattern) if p.is_file())


def system() -> System:
    return {"darwin": System.MACOS, "win32": System.WINDOWS}.get(sys.platform, System.LINUX)


def find(env: Mapping[str, str] | None = None, home: Path | None = None) -> Machine:
    """This machine, as its environment describes it."""
    env, home, here = env if env is not None else os.environ, home or Path.home(), system()
    local = Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local")
    config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    share = Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")
    mise_data = Path(env.get("MISE_DATA_DIR") or (local if here is System.WINDOWS else share) / "mise")
    mise = _mise(here, env, home, local)
    git = _git(env, local) if here is System.WINDOWS else None
    roaming = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
    return Machine(
        system=here,
        data=home / ".rscode",
        extensions=home / ".rscode" / "extensions",
        mise_config=Path(env.get("MISE_CONFIG_DIR") or config / "mise"),
        shims=mise_data / "shims",
        tool_config=roaming if here is System.WINDOWS else config,
        editor=_editor(here, env, home, local),
        mise=mise
        or str(_mise_folder(here, home, local) / ("mise.exe" if here is System.WINDOWS else "mise")),
        has_mise=mise is not None,
        git=git,
        missing=_missing(here, env, git),
        shell=None if here is System.WINDOWS else _shell(here, env, home, config),
    )


def _editor(here: System, env: Mapping[str, str], home: Path, local: Path) -> Editor:
    folders = [Path(root)] if (root := env.get("RSCODE_ROOT")) else []
    if here is System.MACOS:
        folders += [d / "RSCode.app" / "Contents" for d in (Path("/Applications"), home / "Applications")]
    elif here is System.WINDOWS:
        folders += [
            local / "Programs" / "RSCode",
            Path(env.get("PROGRAMFILES", "C:/Program Files")) / "RSCode",
        ]
    else:
        folders += [Path("/usr/share/rscode"), Path("/opt/rscode"), Path("/usr/lib/rscode")]
    if command := shutil.which("rscode", path=env.get("PATH")):
        folders += list(Path(command).resolve().parents)[:3]  # its launcher is in the application's bin/
    found = next((editor for folder in folders if (editor := editor_in(here, folder))), None)
    return found or _layout(here, _editor_folder(here, home, local), None)


def _editor_folder(here: System, home: Path, local: Path) -> Path:
    """Where its installer puts it."""
    if here is System.WINDOWS:
        return local / "Programs" / "RSCode"
    if here is System.LINUX:
        return Path("/usr/share/rscode")
    everyone = Path("/Applications")
    return (everyone if os.access(everyone, os.W_OK) else home / "Applications") / "RSCode.app" / "Contents"


def editor_in(here: System, folder: Path) -> Editor | None:
    app = folder / ("Resources" if here is System.MACOS else "resources") / "app"
    try:
        product = json.loads((app / "product.json").read_text(encoding="utf-8"))
        version = f"{product['version']}.{product['release']}"
    except (OSError, ValueError, KeyError):
        return None
    editor = _layout(here, folder, version)
    return editor if editor.program.is_file() else None


def _layout(here: System, folder: Path, version: str | None) -> Editor:
    if here is System.MACOS:
        resources = folder / "Resources"
        cli = resources / "app" / "out" / "cli.js"
        return Editor(version, folder / "MacOS" / "rscode", cli, resources / "bun")
    exe = ".exe" if here is System.WINDOWS else ""
    cli = folder / "resources" / "app" / "out" / "cli.js"
    return Editor(version, folder / f"rscode{exe}", cli, folder / f"bun{exe}")


def _mise(here: System, env: Mapping[str, str], home: Path, local: Path) -> str | None:
    # kixit's own first, by its full path: its folder has to be on PATH.
    installed = _mise_folder(here, home, local) / ("mise.exe" if here is System.WINDOWS else "mise")
    if installed.is_file():
        return str(installed)
    return "mise" if shutil.which("mise", path=env.get("PATH")) else None


def _mise_folder(here: System, home: Path, local: Path) -> Path:
    """Where kixit installs it: where its own installer does, but Windows, which has none."""
    return local / "Programs" / "mise" if here is System.WINDOWS else home / ".local" / "bin"


def _git(env: Mapping[str, str], local: Path) -> Path | None:
    if shutil.which("git", path=env.get("PATH")):
        return None
    everyone = Path(env.get("PROGRAMFILES", "C:/Program Files")) / "Git"
    return everyone if (everyone / "cmd" / "git.exe").is_file() else local / "Programs" / "Git"


def _missing(here: System, env: Mapping[str, str], git: Path | None) -> tuple[str, ...]:
    path = env.get("PATH")
    if here is System.WINDOWS:
        return ("git",) if git and not (git / "cmd" / "git.exe").is_file() else ()
    if here is System.MACOS:  # /usr/bin/git is there without Apple's tools, and only asks for them
        return () if _own_git(path) or _apple_tools() else ("git",)
    needed = {"git": "git", "bwrap": "bubblewrap", "socat": "socat", "rg": "ripgrep"}
    return tuple(package for program, package in needed.items() if not shutil.which(program, path=path))


def _apple_tools() -> bool:
    command = shutil.which("xcode-select")
    if command is None:
        return False
    return subprocess.run([command, "-p"], capture_output=True, check=False).returncode == 0


def _own_git(path: str | None) -> bool:
    found = shutil.which("git", path=path)
    return found is not None and found != "/usr/bin/git"


def _shell(here: System, env: Mapping[str, str], home: Path, config: Path) -> Shell | None:
    name = Path(env.get("SHELL", "")).name
    if name == "zsh":
        folder = Path(env.get("ZDOTDIR") or home)
        return Shell(name, folder / ".zshrc", (folder / ".zprofile", folder / ".zshenv"))
    if name == "bash":
        login = [home / f for f in (".bash_profile", ".bash_login", ".profile")]
        if here is System.LINUX:  # its terminals start a shell that isn't a login one
            return Shell(name, home / ".bashrc", tuple(login))
        startup = next((p for p in login if p.is_file()), login[0])
        return Shell(name, startup, (home / ".bashrc", *(p for p in login if p != startup)))
    if name == "fish":
        return Shell(name, config / "fish" / "conf.d" / "kixit.fish", (config / "fish" / "config.fish",))
    return None
