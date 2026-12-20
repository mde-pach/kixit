"""The written workflows and kixit's central ones must pass actionlint (with shellcheck)."""

import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import pyproject
from fakes import MemoryFiles
from test_setup import DEFAULTS, run

from kixit.recipes.python_lib import classifiers as cls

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
