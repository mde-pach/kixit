"""The written workflows and kixit's central ones must pass actionlint (with shellcheck)."""

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import pyproject
from fakes import MemoryFiles
from test_setup import DEFAULTS, run

from kixit.recipes.python_lib import classifiers as cls
from kixit.recipes.python_lib.recipe import CENTRAL

ROOT = Path(__file__).parent.parent
ACTIONLINT = shutil.which("actionlint")
pytestmark = pytest.mark.skipif(ACTIONLINT is None, reason="actionlint is not installed")


def _actionlint(*paths: Path) -> subprocess.CompletedProcess[str]:
    assert ACTIONLINT is not None
    return subprocess.run([ACTIONLINT, *map(str, paths)], capture_output=True, text=True, check=False)


@pytest.mark.parametrize("docs", [False, True])
@pytest.mark.parametrize("changelog", [False, True])
@pytest.mark.parametrize("services", [False, True])
def test_written_workflows_pass(tmp_path: Path, docs: bool, changelog: bool, services: bool) -> None:
    files = MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})
    if docs:
        files.write("mkdocs.yml", "site_name: demo\n")
    if changelog:
        files.write("CHANGELOG.md", "# Changelog\n")
    if services:
        run(
            files,
            DEFAULTS[0],
            ["compose", "testcontainers", "services"],
            "compose.yaml",
            '{"pg": {"image": "postgres:17", "ports": ["5432:5432"]}}',
            'pytest -m "not pg"',
            "echo 'ready'",
        )
    else:
        run(files, *DEFAULTS)
    for path, text in files.files.items():
        if path.startswith(".github/"):
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(text)
    workflows = sorted((tmp_path / ".github/workflows").glob("*.yml"))
    # the local reusable call in python-versions.yml resolves against the cwd's repository
    done = subprocess.run(
        [str(ACTIONLINT), *(str(w.relative_to(tmp_path)) for w in workflows)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr


def test_central_workflows_pass() -> None:
    done = _actionlint(*sorted((ROOT / ".github/workflows").glob("*.yml")))
    assert done.returncode == 0, done.stdout + done.stderr


LEVEL = {"none": 0, "read": 1, "write": 2}


def _granted(job: dict[str, object]) -> dict[str, int]:
    permissions = job.get("permissions") or {}
    assert isinstance(permissions, dict)
    return {str(k): LEVEL[str(v)] for k, v in permissions.items()}


def _called(uses: str, written: dict[str, str]) -> dict[str, object] | None:
    """The workflow a job's `uses:` calls: one written next to it, or a central one in this repo."""
    if uses.startswith("./"):
        text = written.get(uses[2:])
    elif uses.startswith(f"{CENTRAL}/") and "@" in uses:
        text = (ROOT / uses.removeprefix(f"{CENTRAL}/").split("@")[0]).read_text()
    else:
        return None
    assert text is not None, uses
    loaded: dict[str, object] = yaml.safe_load(text)
    return loaded


def test_callers_grant_what_the_called_workflows_ask() -> None:
    # GitHub refuses to start a run whose called workflow asks for more than the caller grants
    files = MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})
    files.write("mkdocs.yml", "site_name: demo\n")
    run(files, *DEFAULTS)
    written = {p: t for p, t in files.files.items() if p.startswith(".github/workflows/")}
    short = []
    for path, text in written.items():
        jobs: dict[str, dict[str, object]] = yaml.safe_load(text)["jobs"]
        for name, job in jobs.items():
            called = _called(str(job.get("uses", "")), written)
            if called is None:
                continue
            granted = _granted(job)
            called_jobs = called["jobs"]
            assert isinstance(called_jobs, dict)
            for inner_name, inner in called_jobs.items():
                for scope, level in _granted(inner).items():
                    if granted.get(scope, 0) < level:
                        short.append(f"{path} {name} -> {inner_name}: {scope}")
    assert short == []


def test_the_tests_job_keeps_uv_settings_to_its_own_uv() -> None:
    # tests that run uv themselves (a README walkthrough, an installer test) must see a user's environment
    checks = yaml.safe_load((ROOT / ".github/workflows/python-checks.yml").read_text())
    steps = checks["jobs"]["tests"]["steps"]
    assert not [s for s in steps if "GITHUB_ENV" in s.get("run", "") and "UV_" in s.get("run", "")]
    pytest_step = next(s for s in steps if s.get("name") == "pytest")
    assert 'with=(--locked "${with[@]}")' in pytest_step["run"]


def _workflows(docs: bool) -> dict[str, Any]:
    files = MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})
    if docs:
        files.write("mkdocs.yml", "site_name: demo\n")
    run(files, *DEFAULTS)
    return {p: yaml.safe_load(t) for p, t in files.files.items() if p.startswith(".github/workflows/")}


def test_pull_request_docs_are_built_and_previewed_by_ci_for_the_report() -> None:
    workflows = _workflows(docs=True)
    ci = workflows[".github/workflows/ci.yml"]["jobs"]
    assert isinstance(ci, dict)
    assert {"start", "docs", "preview"} <= set(ci)
    # a pull request that changes no docs skips them
    assert ci["docs"]["if"] == "needs.start.outputs.docs == 'build'"
    assert set(ci["report"]["needs"]) == {"start", "checks", "build", "docs", "preview"}
    assert ci["report"]["with"] == {
        "preview-url": "${{ needs.preview.outputs.url }}",
        "docs": "${{ needs.start.outputs.docs }}",
    }
    # docs.yml no longer previews pull requests, it only removes the preview when one closes
    docs = workflows[".github/workflows/docs.yml"]
    assert docs[True]["pull_request"] == {"types": ["closed"]}  # yaml reads `on` as True
    steps = docs["jobs"]["deploy"]["steps"]
    previews = [s for s in steps if "pr-preview-action" in str(s.get("uses", ""))]
    assert [s["with"]["action"] for s in previews] == ["remove"]
    # one comment on the PR, the report's: the preview action posts none, deploying or removing
    preview = yaml.safe_load((ROOT / ".github/workflows/docs-preview.yml").read_text())
    deploy = next(s for s in preview["jobs"]["preview"]["steps"] if "pr-preview-action" in str(s.get("uses")))
    assert [deploy["with"]["comment"], *(s["with"]["comment"] for s in previews)] == [False, False]


def test_without_docs_ci_has_no_docs_jobs() -> None:
    ci = _workflows(docs=False)[".github/workflows/ci.yml"]["jobs"]
    assert isinstance(ci, dict)
    assert set(ci) == {"start", "checks", "build", "report"}
    assert "with" not in ci["report"]
