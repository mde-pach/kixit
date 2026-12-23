"""rscode's extensions, mise's tools and the GitHub CLI's sign-in, as settings of the machine; and the
releases of rscode-setup, which say what they should be."""

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from collections.abc import Mapping, Sequence
from functools import cached_property
from pathlib import Path

import httpx2
from githubkit import GitHub
from githubkit.exception import GitHubException, RequestFailed

from kixit.adapters import programs
from kixit.core.plan import SettingChange
from kixit.core.ports import SettingsError
from kixit.core.recipe import RecipeError
from kixit.recipes.rscode.bundle import Bundle
from kixit.recipes.rscode.machine import Machine, System
from kixit.recipes.rscode.recipe import GONE, NOT_ON_PATH, ON_PATH, SIGNED_IN

SETUP = "mde-pach/rscode-setup"
ASSET = "rscode-setup.zip"
DISABLED = "extensionsIdentifiers/disabled"
MISSING = "-"

# GitHub Pull Requests reads people's emails: GitHub refuses its queries without the last two.
SCOPES = ("repo", "workflow", "read:user", "user:email")
COVERED_BY = {"read:user": "user", "user:email": "user"}


def latest_setup(folder: Path, token: str | None = None) -> None:
    """Unpacks rscode-setup's latest release in `folder`."""
    owner, repo = SETUP.split("/")
    try:
        client = GitHub(token) if token else GitHub()
        release = client.rest.repos.get_latest_release(owner, repo).json()
        asset = next((a for a in release["assets"] if a["name"] == ASSET), None)
        if asset is None:
            raise RecipeError(f"{SETUP} {release['tag_name']} has no {ASSET}")
        headers = {"Accept": "application/octet-stream"} | (
            {"Authorization": f"Bearer {token}"} if token else {}
        )
        answer = httpx2.get(asset["url"], headers=headers, follow_redirects=True, timeout=60)
        answer.raise_for_status()
    except RequestFailed as error:
        status = error.response.status_code
        raise RecipeError(f"no release of {SETUP} to install (HTTP {status})") from error
    except (GitHubException, httpx2.HTTPError) as error:
        raise RecipeError(f"can't download the latest release of {SETUP}: {error}") from error
    digest = asset.get("digest")
    if digest and digest != f"sha256:{hashlib.sha256(answer.content).hexdigest()}":
        raise RecipeError(f"{ASSET} of {release['tag_name']} isn't the file GitHub has the checksum of")
    with zipfile.ZipFile(io.BytesIO(answer.content)) as archive:
        archive.extractall(folder)


class MachineSettings:
    """What the recipe sets besides files, by `kind:name` keys."""

    title = "Tools and extensions"
    where = "this machine"

    def __init__(self, machine: Machine, bundle: Bundle, *, interactive: bool) -> None:
        self.machine = machine
        self.bundle = bundle
        self.interactive = interactive

    def read(self, key: str) -> str:
        kind, _, name = key.partition(":")
        match kind:
            case "program":
                return MISSING  # asked for only where the machine doesn't have it
            case "tool":
                return self._tools.get(name, MISSING)
            case "path":
                return ON_PATH if all(map(_on_user_path, self.machine.path)) else NOT_ON_PATH
            case "extension":
                return self._extensions.get(name.lower(), MISSING)
            case "own":
                return self._own(name)
            case "retired":
                return self._extensions.get(name.lower(), GONE)
            case "off":
                off = {name.lower() for name in read_disabled(self._state)}
                return f"{sum(name.lower() in off for name in self.bundle.off)} off"
            case "github":
                missing = self._missing_scopes()
                if missing is None:
                    return "not signed in"
                return f"without {', '.join(missing)}" if missing else SIGNED_IN
        raise SettingsError(f"unknown setting {key}")

    def question(self, count: int) -> str:
        if self._running():
            raise SettingsError("Quit rscode, then run this again: it is open, and would undo the changes.")
        what = f"{count} changes to the programs, tools and extensions"
        return f"Apply {what}? The first time downloads over 1 GB."

    def apply(self, change: SettingChange) -> None:
        kind, _, name = change.key.partition(":")
        match kind:
            case "program":
                self._install(name, change.wanted)
            case "tool":
                self._run([self._mise, "install", "--yes", f"{name}@{change.wanted}"])
            case "path":
                _add_to_user_path([p for p in self.machine.path if not _on_user_path(p)])
            case "extension":
                self._cli("--install-extension", f"{name}@{change.wanted}", "--force")
            case "own":
                self._cli("--install-extension", str(self.bundle.own[name].file), "--force")
            case "retired":
                self._cli("--uninstall-extension", name)
            case "off":
                disabled = read_disabled(self._state)
                have = {name.lower() for name in disabled}
                write_disabled(
                    self._state, [*disabled, *(name for name in self.bundle.off if name.lower() not in have)]
                )
            case "github":
                self._sign_in()

    # ── mise ─────────────────────────────────────────────────────────────

    @property
    def _mise(self) -> str:
        return shutil.which(self.machine.mise) or self.machine.mise

    @cached_property
    def _tools(self) -> dict[str, str]:
        """The wanted version where it is installed, else the newest that is."""
        if not self.machine.has_mise:
            return {}
        listed: dict[str, list[dict[str, str]]] = json.loads(
            self._run([self._mise, "ls", "--installed", "--json"])
        )
        wanted = {tool.name: tool.version for tool in self.bundle.tools}
        tools: dict[str, str] = {}
        for name, versions in listed.items():
            found = [v["version"] for v in versions]
            if found:
                tools[name] = wanted[name] if wanted.get(name) in found else found[-1]
        return tools

    # ── rscode ───────────────────────────────────────────────────────────

    @property
    def _state(self) -> Path:
        return self.machine.data / "User" / "globalStorage" / "state.vscdb"

    @cached_property
    def _extensions(self) -> dict[str, str]:
        if self.machine.editor.version is None:
            return {}
        listed = self._cli("--list-extensions", "--show-versions").splitlines()
        pairs = (line.strip().rsplit("@", 1) for line in listed if "@" in line)
        return {name.lower(): version for name, version in pairs}

    def _own(self, name: str) -> str:
        """Ours change without a new version while they are worked on: the code is compared too."""
        version, own = self._extensions.get(name.lower(), MISSING), self.bundle.own[name]
        if version != own.version:
            return version
        code = "dist/extension.js"
        installed = self.machine.extensions / f"{name.lower()}-{version}" / code
        with zipfile.ZipFile(own.file) as vsix:
            same = installed.is_file() and installed.read_bytes() == vsix.read(f"extension/{code}")
        return version if same else f"{version}, another build"

    def _cli(self, *args: str) -> str:
        """rscode's command line, started as its own launcher does."""
        editor = self.machine.editor
        folders = [
            "--user-data-dir",
            str(self.machine.data),
            "--extensions-dir",
            str(self.machine.extensions),
        ]
        return self._run(
            [str(editor.program), str(editor.cli), *folders, *args], {"ELECTRON_RUN_AS_NODE": "1"}
        )

    def _running(self) -> bool:
        """Whether an rscode is open on this data folder: its command line names the folder, or none for the
        user's own."""
        editor = self.machine.editor
        if editor.version is None:
            return False
        if self.machine.system is System.WINDOWS:
            query = "Get-CimInstance Win32_Process -Filter \"Name='rscode.exe'\" | ForEach-Object CommandLine"
            command = ["powershell", "-NoProfile", "-Command", query]
        else:
            command = ["ps", "-axww", "-o", "command="]
        listed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", check=False)
        data = str(self.machine.data)
        own = self.machine.data == Path.home() / ".rscode"
        for line in listed.stdout.splitlines():
            if not line.strip().strip('"').startswith(str(editor.program)) or str(editor.cli) in line:
                continue
            if data in line or (own and "--user-data-dir" not in line):
                return True
        return False

    def _install(self, name: str, version: str) -> None:
        programs.install(name, self.machine, version, interactive=self.interactive)

    # ── GitHub ───────────────────────────────────────────────────────────

    def _gh(self) -> str | None:
        shim = Path(self.machine.shim("gh"))
        return str(shim) if shim.is_file() else shutil.which("gh")

    def _missing_scopes(self) -> list[str] | None:
        """The permissions to add to the GitHub CLI's sign-in; None when it isn't signed in."""
        gh = self._gh()
        if gh is None:
            return None
        try:
            answer = self._run([gh, "api", "--hostname", "github.com", "--include", "user"])
        except SettingsError:
            return None
        header = re.search(r"^x-oauth-scopes: *(.*)$", answer, re.IGNORECASE | re.MULTILINE)
        has = {s.strip() for s in header[1].split(",")} if header else set()
        return [s for s in SCOPES if s not in has and COVERED_BY.get(s) not in has]

    def _sign_in(self) -> None:
        """Signs in, or adds what is missing: the GitHub CLI has the user confirm once, in the browser."""
        missing, gh = self._missing_scopes(), self._gh()
        if missing == []:
            return  # the CLI came with the tools, and finds an earlier sign-in
        if gh is None:
            raise SettingsError("the GitHub CLI isn't installed")
        verb = "login" if missing is None else "refresh"
        args = ["auth", verb, "--hostname", "github.com", "--scopes", ",".join(missing or SCOPES)]
        if not self.interactive:
            raise SettingsError(f"confirm it in your browser: run gh {' '.join(args)}")
        command = [gh, *args, *(["--web"] if verb == "login" else [])]
        if subprocess.run(command, env=self._env(), check=False).returncode:
            raise SettingsError(f"run it again yourself: gh {' '.join(args)}")

    # ─────────────────────────────────────────────────────────────────────

    def _run(self, command: Sequence[str], env: Mapping[str, str] | None = None) -> str:
        """What a program prints. Run from the home folder: a project's own mise.toml isn't what is set up."""
        try:
            done = subprocess.run(
                command,
                cwd=Path.home(),
                env={**self._env(), **(env or {})},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except FileNotFoundError as error:
            raise SettingsError(f"{Path(command[0]).name} isn't installed") from error
        if done.returncode:
            raise SettingsError(
                reason(done.stderr or done.stdout) or f"{command[0]} failed ({done.returncode})"
            )
        return done.stdout

    def _env(self) -> dict[str, str]:
        """The tools' stand-ins call mise, which a terminal opened before it was installed doesn't find."""
        found = [str(p) for p in (*self.machine.path, self.machine.git and self.machine.git / "cmd") if p]
        return {**os.environ, "PATH": os.pathsep.join([os.environ.get("PATH", ""), *found])}


def reason(output: str) -> str:
    """The end of what a failed program said; for mise, its errors, without its version and advice."""
    lines = [line.strip() for line in re.sub(r"\x1b\[[0-9;]*m", "", output).splitlines() if line.strip()]
    errors = [line.partition("ERROR")[2].strip() for line in lines if line.startswith("mise ERROR")]
    errors = [line for line in errors if not line.startswith(("Version:", "Run with"))]
    return " ".join(errors[:3] or lines[-3:])


def read_disabled(state: Path) -> list[str]:
    """The extensions rscode's Extensions view records as disabled."""
    if not state.is_file():
        return []
    with contextlib.closing(sqlite3.connect(state)) as db:
        table = "select 1 from sqlite_master where name = 'ItemTable'"
        if not db.execute(table).fetchone():
            return []
        row = db.execute("select value from ItemTable where key = ?", (DISABLED,)).fetchone()
    return [entry["id"] for entry in json.loads(row[0])] if row else []


def write_disabled(state: Path, names: list[str]) -> None:
    state.parent.mkdir(parents=True, exist_ok=True)
    value = json.dumps([{"id": name} for name in names])
    with contextlib.closing(sqlite3.connect(state)) as db, db:
        db.execute("create table if not exists ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB)")
        db.execute("insert into ItemTable (key, value) values (?, ?)", (DISABLED, value))


# The user's PATH on Windows is a value of the registry; elsewhere, the shell's startup file sets it.


def _on_user_path(folder: Path) -> bool:
    if sys.platform != "win32":
        return True
    return str(folder).lower() in (part.lower() for part in _user_path()[0].split(";"))


def _user_path() -> tuple[str, int]:
    if sys.platform != "win32":
        return "", 0
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return "", winreg.REG_EXPAND_SZ
    return str(value), kind


def _add_to_user_path(folders: Sequence[Path]) -> None:
    if sys.platform != "win32":
        return
    import ctypes
    import winreg

    value, kind = _user_path()
    parts = [*map(str, folders), *(part for part in value.split(";") if part)]
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "Path", 0, kind, ";".join(parts))
    # Tells the running programs, so that one started from now on has it.
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 5000, None)
