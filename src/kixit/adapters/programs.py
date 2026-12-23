"""Installs what the setup runs on, where the machine doesn't have it: rscode, mise and Git, each as its
system does it. Downloads come from the programs' own releases, checked against GitHub's checksums."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path

import httpx2
from githubkit import GitHub
from githubkit.exception import GitHubException

from kixit.adapters.github import token
from kixit.core.ports import SettingsError, SettingsStop
from kixit.recipes.rscode.machine import Machine, System

RSCODE, MISE, GIT = "rokartur/rscode", "jdx/mise", "git-for-windows/git"
SILENT = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")  # of the installers on Windows

# How a Linux distribution installs packages: the ending of rscode's own, then the commands.
MANAGERS: dict[str, tuple[str, tuple[tuple[str, ...], ...]]] = {
    "apt-get": (".deb", (("apt-get", "update", "-q"), ("apt-get", "install", "-y", "-q"))),
    "dnf": (".rpm", (("dnf", "install", "-y"),)),
    "zypper": (".rpm", (("zypper", "--non-interactive", "install", "--allow-unsigned-rpm"),)),
    "pacman": (".pacman", (("pacman", "-Sy"), ("pacman", "-S", "--noconfirm", "--needed"))),
}


def install(name: str, machine: Machine, version: str, *, interactive: bool) -> None:
    """Raises SettingsStop when it is one that all the rest needs."""
    with tempfile.TemporaryDirectory(prefix="kixit-", ignore_cleanup_errors=True) as folder:
        match name:
            case "rscode" | "mise":
                try:
                    if name == "mise":
                        _mise(machine, Path(folder))
                    else:
                        _rscode(machine, version, Path(folder), interactive=interactive)
                except (SettingsError, OSError) as error:
                    raise SettingsStop(f"{error}. The rest needs it: run this again.") from error
            case "packages":
                _packages(machine, Path(folder), interactive=interactive)
            case _:
                raise SettingsError(f"unknown program {name}")


def _arm() -> bool:
    return platform.machine().lower() in ("arm64", "aarch64")


def _rscode(machine: Machine, version: str, folder: Path, *, interactive: bool) -> None:
    arch, tag = "arm64" if _arm() else "x64", f"v{version}"
    if machine.system is System.WINDOWS:  # its only Windows build, which Windows on Arm runs too
        file = download(RSCODE, tag, lambda n: n == f"RSCodeUserSetup-x64-{version}.exe", folder)
        _call([str(file), *SILENT, "/MERGETASKS=!runcode"])
    elif machine.system is System.MACOS:
        file = download(RSCODE, tag, lambda n: n == f"RSCode-{version}-darwin-{arch}.zip", folder)
        _call(["ditto", "-x", "-k", str(file), str(folder / "app")])
        app = machine.editor.program.parents[2]
        app.parent.mkdir(parents=True, exist_ok=True)
        _call(["ditto", str(folder / "app" / app.name), str(app)])
    else:
        manager = _manager()
        ending = MANAGERS[manager][0]
        file = download(RSCODE, tag, lambda n: n == f"RSCode-{version}-linux-{arch}{ending}", folder)
        if manager == "pacman":  # rscode is built on OpenSSL 3; its package asks for any, and Arch is at 4
            _install_packages(manager, ["openssl-3"], interactive=interactive)
        folder.chmod(0o755)  # apt reads it as a user of its own
        _install_packages(manager, [str(file)], interactive=interactive)


def _mise(machine: Machine, folder: Path) -> None:
    target = Path(machine.mise)
    arch, name = "arm64" if _arm() else "x64", target.name
    ending = ".zip" if machine.system is System.WINDOWS else ".tar.gz"
    file = download(MISE, None, lambda n: n.endswith(f"-{machine.system}-{arch}{ending}"), folder)
    if ending == ".zip":
        with zipfile.ZipFile(file) as archive:
            archive.extractall(folder)
    else:
        with tarfile.open(file) as archive:
            archive.extractall(folder, filter="data")
    target.parent.mkdir(parents=True, exist_ok=True)
    for program in (folder / "mise" / "bin").iterdir():
        if program.name == name or machine.system is System.WINDOWS:  # there, its shims' program too
            shutil.copy2(program, target.parent / program.name)


def _packages(machine: Machine, folder: Path, *, interactive: bool) -> None:
    if machine.system is System.WINDOWS:
        file = download(GIT, None, lambda n: n.startswith("Git-") and n.endswith("-64-bit.exe"), folder)
        _call([str(file), *SILENT, "/CURRENTUSER", f"/DIR={machine.git}"])
    elif machine.system is System.MACOS:
        # Apple's command line tools: macOS asks the user itself, in a window, and installs them.
        _call(["xcode-select", "--install"])
        raise SettingsError("confirm it in the window macOS opened; it installs on its own")
    else:
        _install_packages(_manager(), list(machine.missing), interactive=interactive)


def _manager() -> str:
    found = next((name for name in MANAGERS if shutil.which(name)), None)
    if found is None:
        raise SettingsError(f"kixit knows none of this system's package managers ({', '.join(MANAGERS)})")
    return found


def _install_packages(manager: str, packages: list[str], *, interactive: bool) -> None:
    *before, install_them = MANAGERS[manager][1]
    if manager == "pacman" and Path(packages[0]).is_absolute():
        install_them = ("pacman", "-U", "--noconfirm")
    for command in (*before, (*install_them, *packages)):
        _as_root(command, interactive=interactive)


def _as_root(command: tuple[str, ...], *, interactive: bool) -> None:
    """Runs it as root: sudo asks for the password in the terminal, when there is one."""
    if sys.platform != "win32" and os.geteuid() != 0:
        if shutil.which("sudo") is None:
            raise SettingsError(f"needs root: {' '.join(command)}")
        command = ("sudo", *(() if interactive else ("-n",)), *command)
    if not interactive:
        _call(list(command))
    elif subprocess.run(command, check=False).returncode:
        raise SettingsError(f"failed: {' '.join(command)}")


def _call(command: list[str]) -> None:
    done = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.returncode:
        said = " ".join((done.stderr or done.stdout).strip().splitlines()[-3:])
        raise SettingsError(said or f"{Path(command[0]).name} failed ({done.returncode})")


def download(repo: str, tag: str | None, wanted: Callable[[str], bool], folder: Path) -> Path:
    """A file of a release (the latest without `tag`), once it is the one GitHub has the checksum of."""
    owner, name = repo.split("/")
    try:
        client = GitHub(token())  # kept: it is what its answers go through
        repos = client.rest.repos
        answer = repos.get_release_by_tag(owner, name, tag) if tag else repos.get_latest_release(owner, name)
        release = answer.json()
        asset = next((a for a in release["assets"] if wanted(a["name"])), None)
        if asset is None:
            raise SettingsError(f"{repo} {release['tag_name']} has no build for this machine")
        file, digest = folder / asset["name"], hashlib.sha256()
        url = asset["browser_download_url"]
        with httpx2.stream("GET", url, follow_redirects=True, timeout=60) as got, file.open("wb") as out:
            got.raise_for_status()
            for chunk in got.iter_bytes():
                digest.update(chunk)
                out.write(chunk)
    except (GitHubException, httpx2.HTTPError) as error:
        raise SettingsError(f"can't download {repo}: {error}") from error
    if asset.get("digest") != f"sha256:{digest.hexdigest()}":
        raise SettingsError(f"{asset['name']} isn't the file GitHub has the checksum of")
    return file
