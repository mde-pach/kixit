import subprocess
from pathlib import Path

import httpx2
import pytest
from githubkit import GitHub

from kixit.adapters.files import LocalFiles
from kixit.adapters.git import LocalGit
from kixit.adapters.github import GitHubApi
from kixit.core.ports import Repository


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


# ---- GitHub settings, against GitHub's answers as measured ----------------------------------------

ENV = {
    "id": 1,
    "node_id": "EN_1",
    "name": "pypi",
    "url": "https://api.github.com/repos/someone/demo/environments/pypi",
    "html_url": "https://github.com/someone/demo/deployments/activity_log?environments_filter=pypi",
    "created_at": "2026-12-09T23:40:34Z",
    "updated_at": "2026-12-09T23:40:34Z",
    "protection_rules": [],
}
NOT_FOUND = {"message": "Not Found", "documentation_url": "https://docs.github.com/rest", "status": "404"}


class Answers(httpx2.BaseTransport):
    """GitHub's answers by path; anything else is a 404."""

    def __init__(self, routes: dict[str, tuple[int, object]]) -> None:
        self.routes = routes

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        status, body = self.routes.get(request.url.path, (404, NOT_FOUND))
        return httpx2.Response(status, json=body)


def github(routes: dict[str, tuple[int, object]]) -> GitHubApi:
    return GitHubApi(GitHub("token", transport=Answers(routes)))


PYPI = "/repos/someone/demo/environments/pypi"
REPO = Repository("someone", "demo", "main")


def test_environment_missing() -> None:
    assert github({}).read_setting(REPO, "environment-pypi") == "missing"


def test_environment_without_a_branch_policy_lets_any_ref_deploy() -> None:
    # GitHub has no policy list for it: asking gives 404 (pep660-static's environment)
    api = github({PYPI: (200, {**ENV, "deployment_branch_policy": None})})
    assert api.read_setting(REPO, "environment-pypi") == "any ref"


def test_environment_limited_to_v_tags() -> None:
    policy = {"protected_branches": False, "custom_branch_policies": True}
    tags = {"total_count": 1, "branch_policies": [{"id": 1, "node_id": "P_1", "name": "v*", "type": "tag"}]}
    api = github(
        {
            PYPI: (200, {**ENV, "deployment_branch_policy": policy}),
            f"{PYPI}/deployment-branch-policies": (200, tags),
        }
    )
    assert api.read_setting(REPO, "environment-pypi") == "v* tags only"
