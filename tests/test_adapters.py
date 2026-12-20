import subprocess
from pathlib import Path

import pytest

from kixit.adapters.files import LocalFiles
from kixit.adapters.git import LocalGit


def test_files_round_trip(tmp_path: Path) -> None:
    files = LocalFiles(tmp_path)
    files.write(".github/workflows/ci.yml", "name: ci\n")
    assert files.read(".github/workflows/ci.yml") == "name: ci\n"
    assert files.glob(".github/workflows/*.y*ml") == [".github/workflows/ci.yml"]
    files.remove(".github/workflows/ci.yml")
    assert files.read(".github/workflows/ci.yml") is None


def test_files_stay_inside_the_project(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside the project"):
        LocalFiles(tmp_path / "p").write("../escape.txt", "x")


def test_files_write_lf_line_endings(tmp_path: Path) -> None:
    LocalFiles(tmp_path).write("a.yml", "a\nb\n")
    assert (tmp_path / "a.yml").read_bytes() == b"a\nb\n"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/someone/demo.git",
        "git@github.com:someone/demo.git",
        "https://github.com/someone/demo",
    ],
)
def test_github_remote(tmp_path: Path, url: str) -> None:
    _git(tmp_path, "init", "-q", "-b", "trunk")
    _git(tmp_path, "remote", "add", "origin", url)
    repo = LocalGit(tmp_path).repository()
    assert repo is not None
    assert (repo.slug, repo.default_branch) == ("someone/demo", "trunk")


def test_no_github_remote(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "remote", "add", "origin", "https://gitlab.com/someone/demo.git")
    assert LocalGit(tmp_path).repository() is None


def test_not_a_repository(tmp_path: Path) -> None:
    assert LocalGit(tmp_path).repository() is None
