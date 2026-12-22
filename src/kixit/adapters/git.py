import re
import subprocess
from pathlib import Path

from kixit.core.ports import Repository

_GITHUB_REMOTE = re.compile(r"github\.com[:/](?P<owner>[^/]+)/(?P<name>[^/]+?)(?:\.git)?/?$")


class LocalGit:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _git(self, *args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", *args], cwd=self.root, capture_output=True, text=True, check=False, encoding="utf-8"
            )
        except FileNotFoundError:
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    def repository(self) -> Repository | None:
        url = self._git("remote", "get-url", "origin")
        match = _GITHUB_REMOTE.search(url or "")
        if match is None:
            return None
        head = self._git("symbolic-ref", "--short", "refs/remotes/origin/HEAD")
        branch = (
            head.split("/", 1)[1]
            if head and "/" in head
            else (self._git("branch", "--show-current") or "main")
        )
        return Repository(match["owner"], match["name"], branch)
