"""The written workflows and kixit's central ones must pass actionlint (with shellcheck)."""

import json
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
ACTIONLINT = shutil.which("actionlint")  # the dev group's actionlint-py: never skipped


def _actionlint(*paths: Path) -> subprocess.CompletedProcess[str]:
    assert ACTIONLINT is not None
    return subprocess.run(
        [ACTIONLINT, *map(str, paths)], capture_output=True, text=True, check=False, encoding="utf-8"
    )


@pytest.mark.parametrize("docs", [False, True])
@pytest.mark.parametrize("changelog", [False, True])
@pytest.mark.parametrize("services", [False, True])
def test_written_workflows_pass(tmp_path: Path, docs: bool, changelog: bool, services: bool) -> None:
    files = MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})
    if docs:
        files.write("zensical.toml", '[project]\nsite_name = "demo"\n')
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
            (tmp_path / path).write_text(text, encoding="utf-8")
    workflows = sorted((tmp_path / ".github/workflows").glob("*.yml"))
    # the local reusable call in upkeep.yml resolves against the cwd's repository
    done = subprocess.run(
        [str(ACTIONLINT), *(str(w.relative_to(tmp_path)) for w in workflows)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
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
        text = (ROOT / uses.removeprefix(f"{CENTRAL}/").split("@")[0]).read_text(encoding="utf-8")
    else:
        return None
    assert text is not None, uses
    loaded: dict[str, object] = yaml.safe_load(text)
    return loaded


def test_callers_grant_what_the_called_workflows_ask() -> None:
    # GitHub refuses to start a run whose called workflow asks for more than the caller grants
    files = MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})
    files.write("zensical.toml", '[project]\nsite_name = "demo"\n')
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


# What the libraries' files grant each central workflow they call: the least over every layout kixit
# ever wrote (v0.1.0, v0.2.x, main before fixed files, and the fixed files since 0.3). Those files
# only change when someone runs kixit again, but Dependabot moves their pin: a central workflow asking
# for more makes GitHub refuse their whole run. Never loosen these.
EARLIER_GRANTS: dict[str, dict[str, str]] = {
    "python-checks.yml": {"contents": "read"},
    "python-build.yml": {"contents": "read"},
    "python-report.yml": {"contents": "read", "actions": "read", "pull-requests": "write"},
    "python-release.yml": {"contents": "read", "checks": "read"},
    "python-versions-scan.yml": {"contents": "read"},
    "docs-build.yml": {"contents": "read"},
    "python-start.yml": {"contents": "read", "pull-requests": "write"},
    "docs-preview.yml": {"contents": "write", "pull-requests": "write"},
    "python-docs.yml": {"contents": "write", "actions": "read", "pull-requests": "write"},
    "python-released.yml": {"contents": "write"},
    "python-upkeep.yml": {"contents": "read"},
    "python-upkeep-pr.yml": {"contents": "write", "actions": "write", "pull-requests": "write"},
}


@pytest.mark.parametrize("name", sorted(EARLIER_GRANTS))
def test_files_written_earlier_still_start_after_a_pin_bump(name: str) -> None:
    granted = _granted({"permissions": EARLIER_GRANTS[name]})
    called = yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))
    short = [
        f"{job}: {scope}"
        for job, inner in called["jobs"].items()
        for scope, level in _granted(inner).items()
        if granted.get(scope, 0) < level
    ]
    assert short == []


def test_the_tests_job_keeps_uv_settings_to_its_own_uv() -> None:
    # tests that run uv themselves (a README walkthrough, an installer test) must see a user's environment
    checks = yaml.safe_load((ROOT / ".github/workflows/python-checks.yml").read_text(encoding="utf-8"))
    steps = checks["jobs"]["tests"]["steps"]
    assert not [s for s in steps if "GITHUB_ENV" in s.get("run", "") and "UV_" in s.get("run", "")]
    pytest_step = next(s for s in steps if s.get("name") == "pytest")
    assert 'with=(--locked "${with[@]}")' in pytest_step["run"]


def _workflows(docs: bool) -> dict[str, Any]:
    files = MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})
    if docs:
        files.write("zensical.toml", '[project]\nsite_name = "demo"\n')
    run(files, *DEFAULTS)
    return {p: yaml.safe_load(t) for p, t in files.files.items() if p.startswith(".github/workflows/")}


def test_ci_is_four_parts_and_the_report_waits_for_them() -> None:
    for docs in (False, True):
        ci = _workflows(docs)[".github/workflows/ci.yml"]
        jobs = ci["jobs"]
        assert list(jobs) == ["checks", "build", "docs", "report"]
        assert jobs["report"]["needs"] == ["checks", "build", "docs"]
        # outputs reach the report as one JSON: no wiring to change when a part gains one
        assert jobs["report"]["with"] == {"needs": "${{ toJSON(needs) }}"}
        # closed pull requests run ci.yml, for the docs part to remove the preview
        assert "closed" in ci[True]["pull_request"]["types"]  # yaml reads `on` as True


def test_a_closed_pull_request_only_removes_the_preview() -> None:
    for name, job in (("python-checks", "plan"), ("python-build", "build")):
        called = yaml.safe_load((ROOT / f".github/workflows/{name}.yml").read_text(encoding="utf-8"))
        assert "github.event.action != 'closed'" in called["jobs"][job]["if"], (name, job)
    report = yaml.safe_load((ROOT / ".github/workflows/python-report.yml").read_text(encoding="utf-8"))
    assert report["jobs"]["report"]["if"] == "github.event.action != 'closed'"
    docs = yaml.safe_load((ROOT / ".github/workflows/python-docs.yml").read_text(encoding="utf-8"))
    assert "needs.decide.outputs.state == 'closed'" in docs["jobs"]["remove"]["if"]
    (comment,) = [s for s in docs["jobs"]["decide"]["steps"] if s.get("name") == "Comment on the PR"]
    assert "github.event.action != 'closed'" in comment["if"]


def test_the_docs_part_posts_no_comment_of_its_own() -> None:
    # one comment on the PR, the report's: the preview action posts none, deploying or removing
    docs = yaml.safe_load((ROOT / ".github/workflows/python-docs.yml").read_text(encoding="utf-8"))
    previews = [
        s
        for job in docs["jobs"].values()
        for s in job["steps"]
        if "pr-preview-action" in str(s.get("uses", ""))
    ]
    assert sorted(s["with"]["action"] for s in previews) == ["deploy", "remove"]
    assert {s["with"]["comment"] for s in previews} == {False}


# The central workflows the libraries' files call. A library's files never change once written, so
# none of these is ever renamed or removed; earlier ones stay for files written before 0.3.
CALLED = {
    "python-checks.yml",
    "python-build.yml",
    "python-docs.yml",
    "python-report.yml",
    "python-release.yml",
    "python-released.yml",
    "python-upkeep.yml",
    "python-upkeep-pr.yml",
}
EARLIER = {"python-start.yml", "docs-build.yml", "docs-preview.yml", "python-versions-scan.yml"}


def test_the_called_central_workflows_never_change_name() -> None:
    called = {
        str(job["uses"]).split("/")[-1].split("@")[0]
        for workflow in _workflows(docs=True).values()
        for job in workflow["jobs"].values()
        if str(job.get("uses", "")).startswith(f"{CENTRAL}/")
    }
    assert called == CALLED
    assert set(EARLIER_GRANTS) >= CALLED | EARLIER  # each with its frozen grant
    present = {p.name for p in (ROOT / ".github/workflows").glob("*.yml")}
    assert present >= CALLED | EARLIER


def test_the_build_sees_the_tags_the_version_comes_from() -> None:
    build = yaml.safe_load((ROOT / ".github/workflows/python-build.yml").read_text(encoding="utf-8"))
    (checkout,) = [s for s in build["jobs"]["build"]["steps"] if "actions/checkout" in str(s.get("uses"))]
    assert checkout["with"]["fetch-depth"] == 0


def test_the_tests_run_on_the_installed_wheel() -> None:
    checks = yaml.safe_load((ROOT / ".github/workflows/python-checks.yml").read_text(encoding="utf-8"))
    pytest_step = next(s for s in checks["jobs"]["tests"]["steps"] if s.get("name") == "pytest")
    assert "with=(--no-editable " in pytest_step["run"]


def test_the_docs_examples_run_apart_from_the_tests() -> None:
    checks = yaml.safe_load((ROOT / ".github/workflows/python-checks.yml").read_text(encoding="utf-8"))
    run = next(s for s in checks["jobs"]["tests"]["steps"] if s.get("name") == "pytest")["run"]
    assert "--markdown-docs --markdown-docs-syntax=superfences" in run
    assert "-o addopts=" in run and 'junitxml="$REPORT/junit-docs.xml"' in run
    assert '"$found" -ne 5' in run  # no example: nothing to fail


def test_the_report_has_the_dependencies_findings() -> None:
    checks = yaml.safe_load((ROOT / ".github/workflows/python-checks.yml").read_text(encoding="utf-8"))
    run = next(s for s in checks["jobs"]["tests"]["steps"] if s.get("name") == "pytest")["run"]
    assert '--report-log="$REPORT/pytest-log.jsonl"' in run  # the coverage cell's warnings
    report = yaml.safe_load((ROOT / ".github/workflows/python-report.yml").read_text(encoding="utf-8"))
    (audit,) = [s for s in report["jobs"]["report"]["steps"] if s.get("name") == "Audit the dependencies"]
    assert audit["continue-on-error"] is True and "uv audit --frozen" in audit["run"]


def test_the_build_measures_the_import_time(tmp_path: Path) -> None:
    # the step's own Python, on a built wheel in a fresh environment, as the build job runs it
    build = yaml.safe_load((ROOT / ".github/workflows/python-build.yml").read_text(encoding="utf-8"))
    (step,) = [s for s in build["jobs"]["build"]["steps"] if s.get("name") == "Import time"]
    assert step["continue-on-error"] is True  # a chip: it never fails the build
    script = step["run"].split("<<'EOF'\n", 1)[1].rsplit("EOF", 1)[0]
    (tmp_path / "src/slowlib").mkdir(parents=True)
    (tmp_path / "src/slowlib/__init__.py").write_text("import time\ntime.sleep(0.02)\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "slowlib"\nversion = "1.0"\n\n'
        '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n',
        encoding="utf-8",
    )
    subprocess.run(["uv", "build", "-q", "--wheel", "-o", "dist"], cwd=tmp_path, check=True)
    subprocess.run(["uv", "venv", "-q", "venv"], cwd=tmp_path, check=True)
    subprocess.run(
        ["uv", "pip", "install", "-q", "--python", "venv", *map(str, (tmp_path / "dist").glob("*.whl"))],
        cwd=tmp_path,
        check=True,
    )
    python = next(
        p for p in (tmp_path / "venv/bin/python", tmp_path / "venv/Scripts/python.exe") if p.exists()
    )
    subprocess.run(
        [str(python), "-", "out.json"], input=script, text=True, cwd=tmp_path, check=True, encoding="utf-8"
    )
    measured = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert set(measured["imports"]) == {"slowlib"}
    assert measured["import_us"] >= 20_000  # the 20 ms sleep at import
    assert measured["wheel_bytes"] == next((tmp_path / "dist").glob("*.whl")).stat().st_size


def test_the_report_knows_which_jobs_got_a_runner() -> None:
    report = (ROOT / ".github/workflows/python-report.yml").read_text(encoding="utf-8")
    assert "{name, conclusion, html_url, runner_name}" in report
