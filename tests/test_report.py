"""The CI report written by .github/actions/report/report.py, from the files a run leaves."""

import importlib.util
import json
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from types import ModuleType

import pytest
from pytest import MonkeyPatch

SCRIPT = Path(__file__).parents[1] / ".github/actions/report/report.py"
REPO = "https://github.com/acme/svclib"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("report", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["report"] = module
    spec.loader.exec_module(module)
    return module


report = load()

FAILING_SUITE = """
def test_utf8_paths():
    assert "cafe\\u0301" == "café"

def test_help_width():
    width = 79
    assert width <= 72

def test_ok():
    pass
"""
PASSING_SUITE = """
def test_utf8_paths():
    pass

def test_help_width():
    pass

def test_ok():
    pass
"""


def junit(tmp: Path, suite: str) -> str:
    """Real pytest JUnit XML for `suite`, run from a project root like CI does."""
    (tmp / "tests").mkdir(parents=True, exist_ok=True)
    (tmp / "tests/test_io.py").write_text(suite, encoding="utf-8")
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml=j.xml", "tests"],
        cwd=tmp,
        capture_output=True,
        check=False,
    )
    return (tmp / "j.xml").read_text(encoding="utf-8")


def job(python: str, system: str, ok: bool) -> dict[str, str | None]:
    return {
        "name": f"checks / tests ({python}, {system})",
        "conclusion": "success" if ok else "failure",
        "html_url": f"{REPO}/actions/runs/7/job/{python}{system}",
    }


def given_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, failing: bool, base: bool = True) -> Path:
    run = tmp_path / ".report"
    data = run / "data"
    red = {("3.13", "macos"), ("3.14", "macos")} if failing else set()
    cells = [(py, os_) for py in ("3.13", "3.14") for os_ in ("linux", "macos", "windows")]
    jobs: list[dict[str, str | None]] = [job(py, os_, (py, os_) not in red) for py, os_ in cells]
    jobs += [
        {"name": "checks / lint", "conclusion": ("failure" if failing else "success"), "html_url": "lint"},
        {"name": "build / build", "conclusion": "success", "html_url": f"{REPO}/build"},
        {"name": "report / report", "conclusion": None, "html_url": f"{REPO}/report"},
    ]
    run.mkdir()
    (run / "jobs.jsonl").write_text("\n".join(json.dumps(j) for j in jobs), encoding="utf-8")
    (run / "run.json").write_text(
        json.dumps({"name": "ci", "run_number": 42, "html_url": f"{REPO}/actions/runs/7"}), encoding="utf-8"
    )
    sources = tmp_path / "suites"
    red_xml = junit(sources / "red", FAILING_SUITE)
    green_xml = junit(sources / "green", PASSING_SUITE)
    for py in ("3.13", "3.14"):
        for os_ in ("linux", "macos", "windows"):
            cell = data / f"report-tests-{py}-{os_}"
            cell.mkdir(parents=True)
            (cell / "junit.xml").write_text(red_xml if (py, os_) in red else green_xml, encoding="utf-8")
    (data / "report-tests-3.14-linux/coverage.json").write_text(
        json.dumps(
            {
                "totals": {"percent_covered": 91.24},
                "files": {
                    "src/svclib/io.py": {
                        "executed_lines": [1, 2, 40, 41, 42, 47],
                        "missing_lines": [48, 49, 51],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    lint = data / "report-lint"
    lint.mkdir()
    ruff = [
        {
            "code": "E501",
            "filename": str(tmp_path / "src/svclib/io.py"),
            "location": {"row": 42, "column": 111},
            "url": "https://docs.astral.sh/ruff/rules/line-too-long",
        }
    ] * (9 if failing else 0)
    (lint / "ruff.json").write_text(json.dumps(ruff), encoding="utf-8")
    (lint / "format.json").write_text("[]", encoding="utf-8")
    (lint / "ty.json").write_text("[]", encoding="utf-8")
    (run / "changes.diff").write_text(
        "diff --git a/src/svclib/io.py b/src/svclib/io.py\n--- a/src/svclib/io.py\n+++ b/src/svclib/io.py\n"
        "@@ -40,0 +41,11 @@ def read():\n",
        encoding="utf-8",
    )
    if base:
        (run / "base").mkdir()
        (run / "base/summary.json").write_text(
            json.dumps({"sha": "3f2a1bc9" * 5, "tests": 2, "coverage": 91.6, "lint": 0, "seconds": 0}),
            encoding="utf-8",
        )
    (run / "dist").mkdir()
    (run / "dist/svclib-1.4.0-py3-none-any.whl").write_bytes(b"x" * 31_000)
    (data / "report-section-bench").mkdir()
    (data / "report-section-bench/bench.md").write_text(
        "> [!NOTE]\n> #### Benchmarks\n> - parse: 1.2 ms", encoding="utf-8"
    )
    (tmp_path / "pyproject.toml").write_text("[tool.coverage.report]\nfail_under = 85\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("GITHUB_REPOSITORY", "acme/svclib")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("BASE_BRANCH", "main")
    monkeypatch.setenv("HEAD_SHA", "ae51d82" + "0" * 33)
    return run


def rendered(run: Path) -> str:
    text: str = report.render(report.read(run))
    return text


def test_a_failing_run_says_what_failed_first(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=True))
    assert text.startswith("## ❌ Not ready to merge: lint and 2 of 6 test cells failed\n")
    assert "compared with main [`3f2a1bc`]" in text


def test_chips_are_coloured_and_compared_with_the_base(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=True))
    assert "<kbd>🔴 3 tests (+1)</kbd>" in text
    # down from 91.6 but above fail_under = 85
    assert "<kbd>🟠 coverage 91.2 % (\u22120.4)</kbd>" in text
    assert "<kbd>🔴 9 lint (+9)</kbd>" in text


def test_each_python_has_its_own_line_of_linked_systems(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=True))
    line = next(x for x in text.splitlines() if x.startswith("<kbd>🐍 3.13</kbd>"))
    assert f"[<kbd>🟢 Linux</kbd>]({REPO}/actions/runs/7/job/3.13linux)" in line
    assert f"[<kbd>🔴 macOS</kbd>]({REPO}/actions/runs/7/job/3.13macos)" in line
    assert "<kbd>🐍 3.14</kbd>" not in line


def test_failing_tests_show_expected_and_got_with_links(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=True))
    assert "#### Tests · 2 failed on 2 of 6 cells" in text
    row = next(x for x in text.splitlines() if "test_utf8_paths" in x)
    assert "`'café'`" in row.replace("caf\\xe9", "café")
    assert f"{REPO}/blob/ae51d82{'0' * 33}/tests/test_io.py#L3" in row
    assert f"[3.13 macOS]({REPO}/actions/runs/7/job/3.13macos)<br>[3.14 macOS]" in row
    width = next(x for x in text.splitlines() if "test_help_width" in x)
    assert "| `<= 72` | `79` |" in width


def test_lint_rules_link_to_their_docs_and_first_place(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=True))
    assert "> - **ruff** 9 issues: `E501` \u00d79" in text
    assert "> - **ty** clean" in text
    assert "[`E501`](https://docs.astral.sh/ruff/rules/line-too-long) <sub>ruff</sub> | 9 |" in text
    assert "[`src/svclib/io.py:42`]" in text


def test_coverage_lists_uncovered_new_lines(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=True))
    assert "> [!WARNING]\n> #### Coverage · 91.2 %, down but above the limit" in text
    # lines 41-51 were added; 41, 42, 47 run, 48, 49, 51 don't
    assert "**3 of 6** new lines covered" in text
    assert (
        f"| `src/svclib/io.py` | [`48\u201349`]({REPO}/blob/ae51d82{'0' * 33}/src/svclib/io.py#L48-L49)"
        in text
    )


def test_coverage_of_the_installed_wheel_points_at_the_repositorys_files(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    # the tests run on the installed wheel: coverage measures site-packages/svclib/io.py
    run = given_run(tmp_path, monkeypatch, failing=True)
    cover = run / "data/report-tests-3.14-linux/coverage.json"
    measured = json.loads(cover.read_text(encoding="utf-8"))
    measured["files"] = {
        ".venv/lib/python3.14/site-packages/svclib/io.py": measured["files"]["src/svclib/io.py"]
    }
    cover.write_text(json.dumps(measured), encoding="utf-8")
    (tmp_path / "src/svclib").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src/svclib/io.py").write_text("", encoding="utf-8")
    text = rendered(run)
    assert "**3 of 6** new lines covered" in text
    assert "| `src/svclib/io.py` |" in text


@pytest.mark.parametrize(
    ("layout", "expected"),
    [("src/pkg/a.py", "src/pkg/a.py"), ("pkg/a.py", "pkg/a.py"), ("lib/pkg/a.py", "lib/pkg/a.py")],
)
def test_installed_paths_map_to_the_repository(tmp_path: Path, layout: str, expected: str) -> None:
    (tmp_path / layout).parent.mkdir(parents=True)
    (tmp_path / layout).write_text("", encoding="utf-8")
    measured = "/home/runner/work/x/x/.venv/lib/python3.14/site-packages/pkg/a.py"
    assert report.in_repo(measured, tmp_path) == expected
    assert report.in_repo("src/pkg/a.py", tmp_path) == "src/pkg/a.py"  # an editable run's paths
    elsewhere = measured.replace("pkg/a", "other/b")
    assert report.in_repo(elsewhere, tmp_path) == elsewhere  # not in the repository: as measured


API = {
    "packages": ["svclib"],
    "pr": [{"path": "src/svclib/io.py:12", "text": "read(strict): Parameter was added as required"}],
    "release": {
        "tag": "v1.4.2",
        "breaks": [{"path": "src/svclib/io.py:12", "text": "read(strict): Parameter was added as required"}],
        "added": ["svclib.io.Reader"],
        "next": "v2.0.0",
        "kind": "major",
    },
}


def test_the_api_card_shows_this_pull_requests_breaks_and_the_next_version(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    (run / "api.json").write_text(json.dumps(API), encoding="utf-8")
    text = rendered(run)
    assert "> [!WARNING]\n> #### API · 1 breaking change\n" in text
    assert "> - next release: **v2.0.0** (major: 1 breaking change, 1 addition since v1.4.2)" in text
    assert f"[`src/svclib/io.py:12`]({REPO}/blob/ae51d82{'0' * 33}/src/svclib/io.py#L12)" in text
    assert "Breaking changes in this pull request" in text and "`svclib.io.Reader`" in text
    assert text.startswith("## ✅ Ready to merge\n")  # informative: it never fails the run


def test_on_the_default_branch_the_api_card_is_the_next_version(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    (run / "api.json").write_text(json.dumps({**API, "pr": None}), encoding="utf-8")
    text = rendered(run)
    assert "> [!NOTE]\n> #### API · next release v2.0.0\n" in text
    assert "Breaking changes since v1.4.2" in text


@pytest.mark.parametrize(
    ("api", "shown"),
    [
        ({"error": "GitError: no repository"}, "#### API · couldn't be read"),
        ({"packages": []}, None),
        (
            {"packages": ["svclib"], "pr": []},
            "#### API · no breaking change\n> - next release: no v* tag yet",
        ),
    ],
)
def test_the_api_card_without_a_comparison(
    tmp_path: Path, monkeypatch: MonkeyPatch, api: dict[str, object], shown: str | None
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    (run / "api.json").write_text(json.dumps(api), encoding="utf-8")
    text = rendered(run)
    if shown is None:
        assert "#### API" not in text
    else:
        assert shown in text


def test_a_failing_docs_example_is_a_failing_test(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    (run / "data/report-tests-3.14-linux/junit-docs.xml").write_text(
        '<testsuite><testcase classname="README.md" name="[CodeFence#1][line:5]">'
        '<failure message="Error in code block">README.md:7: AssertionError</failure>'
        "</testcase></testsuite>",
        encoding="utf-8",
    )
    # the verdict follows the jobs (the tests job fails with the example); the card lists it
    assert "[CodeFence#1][line:5]" in rendered(run)


def warning(category: str, message: str, filename: str, lineno: int) -> str:
    # the line pytest-reportlog 1.0.0 writes
    return json.dumps(
        {
            "category": category,
            "filename": filename,
            "lineno": lineno,
            "message": message,
            "$report_type": "WarningMessage",
            "when": "runtest",
            "location": None,
        }
    )


def test_the_dependencies_card(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    audit = {
        "summary": {},
        "vulnerabilities": [
            {
                "dependency": {"name": "requests", "version": "2.25.0"},
                "id": "GHSA-1",
                "display_id": "PYSEC-1",
                "fix_versions": ["2.31.0"],
            },
            {
                "dependency": {"name": "requests", "version": "2.25.0"},
                "id": "GHSA-2",
                "display_id": "PYSEC-2",
                "fix_versions": ["2.32.4", "2.33.0"],
            },
            {"dependency": {"name": "idna", "version": "2.10"}, "id": "GHSA-3", "fix_versions": []},
        ],
        "adverse_statuses": [{"dependency": {"name": "oldlib"}, "status": "archived"}],
    }
    (run / "audit.json").write_text(json.dumps(audit), encoding="utf-8")
    (tmp_path / "src/svclib").mkdir(parents=True, exist_ok=True)
    log = [
        warning(
            "DeprecationWarning", "datetime.utcnow() is deprecated", str(tmp_path / "src/svclib/io.py"), 7
        ),
        warning(
            "DeprecationWarning", "datetime.utcnow() is deprecated", str(tmp_path / "src/svclib/io.py"), 7
        ),
        warning(
            "FutureWarning",
            "the default will change",
            "/home/runner/work/x/x/.venv/lib/python3.14/site-packages/pandas/core/frame.py",
            12,
        ),
        warning("UserWarning", "not a deprecation", str(tmp_path / "src/svclib/io.py"), 9),
    ]
    (run / "data/report-tests-3.14-linux/pytest-log.jsonl").write_text("\n".join(log), encoding="utf-8")
    text = rendered(run)
    assert (
        "> [!WARNING]\n> #### Dependencies · 2 vulnerable, 1 unmaintained, 3 deprecation warnings\n" in text
    )
    # the first version fixing every advisory
    assert "> - **`requests` 2.25.0**: fixed in 2.32.4 (PYSEC-1, PYSEC-2)" in text
    assert "> - **`idna` 2.10**: no fixed version yet (GHSA-3)" in text
    assert "`oldlib`" in text
    assert "Deprecations (2 different)" in text
    assert f"[`src/svclib/io.py:7`]({REPO}/blob/ae51d82{'0' * 33}/src/svclib/io.py#L7) | 2 |" in text
    assert "`site-packages/pandas/core/frame.py:12`" in text
    assert "not a deprecation" not in text
    assert text.startswith("## ✅ Ready to merge")  # informative


def test_no_dependency_finding_no_card(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    (run / "audit.json").write_text(
        json.dumps({"vulnerabilities": [], "adverse_statuses": []}), encoding="utf-8"
    )
    assert "#### Dependencies" not in rendered(run)


def build_measures(run: Path, wheel: int, import_us: int) -> None:
    (run / "data/report-build").mkdir(parents=True, exist_ok=True)
    measures = {"wheel_bytes": wheel, "import_us": import_us, "imports": {"svclib": import_us}}
    (run / "data/report-build/build.json").write_text(json.dumps(measures), encoding="utf-8")


def test_the_wheel_size_and_import_time_chips(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    build_measures(run, 30_720, 12_400)
    measured = report.read(run)
    text = report.render(measured)
    assert "wheel 30 kB" in text and "import 12.4 ms" in text
    # saved for the next runs to compare with
    assert (measured.summary()["wheel_bytes"], measured.summary()["import_us"]) == (30_720, 12_400)


@pytest.mark.parametrize(
    ("wheel", "import_us", "shown"),
    [
        (20_480, 3_000, [("green", "wheel 20 kB (+0 B)"), ("green", "import 3.0 ms (±0 ms)")]),
        # the wheel up by half
        (30_720, 3_500, [("orange", "wheel 30 kB (+10 kB)"), ("green", "import 3.5 ms (+0.5 ms)")]),
        # 3 times and 6 ms slower; 4 times but only 3 ms slower is noise
        (20_480, 9_000, [("orange", "import 9.0 ms (+6 ms)")]),
        (2_048, 4_000, [("green", "wheel 2 kB (\u221218 kB)")]),
    ],
)
def test_size_chips_compare_with_the_base_branch(
    tmp_path: Path, monkeypatch: MonkeyPatch, wheel: int, import_us: int, shown: list[tuple[str, str]]
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    base = (
        json.loads((run / "base/summary.json").read_text(encoding="utf-8"))
        if (run / "base/summary.json").exists()
        else {}
    )
    (run / "base").mkdir(exist_ok=True)
    (run / "base/summary.json").write_text(
        json.dumps({**base, "sha": base.get("sha", "b" * 40), "wheel_bytes": 20_480, "import_us": 3_000}),
        encoding="utf-8",
    )
    build_measures(run, wheel, import_us)
    text = rendered(run)
    for level, chip_text in shown:
        assert report.chip(level, chip_text) in text


def test_the_projects_own_sections_come_last(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=True))
    assert text.rstrip().endswith("> [!NOTE]\n> #### Benchmarks\n> - parse: 1.2 ms")


def test_a_green_run_is_ready_to_merge(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=False))
    assert text.startswith("## ✅ Ready to merge\n")
    assert "[!CAUTION]" not in text
    assert "#### Tests · all passed on 6 cells" in text
    assert "- **Lint** ruff, ruff format and ty clean" in text
    assert "[`svclib-1.4.0-py3-none-any.whl`]" in text


def test_without_a_base_run_nothing_is_compared(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=False, base=False))
    assert "nothing on main to compare with yet" in text
    assert "<kbd>🟢 3 tests</kbd>" in text


def test_the_summary_saved_for_the_next_run(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=True)
    monkeypatch.setenv("REPORT_DIR", str(run))
    monkeypatch.setattr(sys, "stdout", open(tmp_path / "out.md", "w", encoding="utf-8"))  # noqa: SIM115
    report.main()
    sys.stdout.close()
    saved = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    assert saved == {
        "sha": "ae51d82" + "0" * 33,
        "tests": 3,
        "coverage": 91.2,
        "lint": 9,
        "seconds": 0,
        "wheel_bytes": None,  # no build measures in this run
        "import_us": None,
    }


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("AssertionError: assert 'a' == 'b'\n  - b\n  + a", ("'b'", "'a'")),
        ("assert 79 <= 72", ("<= 72", "79")),
        ("assert 'x' not in ['x']", ("not in ['x']", "'x'")),
        ("ValueError: boom", None),
        ("assert False", None),
    ],
)
def test_comparisons_are_split_into_expected_and_got(message: str, expected: tuple[str, str] | None) -> None:
    assert report.split_assert(message) == expected


def test_junit_from_windows_runners_has_forward_slash_paths(tmp_path: Path) -> None:
    cell = tmp_path / "report-tests-3.13-windows"
    cell.mkdir()
    (cell / "junit.xml").write_text(
        textwrap.dedent("""\
        <testsuites><testsuite><testcase classname="tests.test_io" name="test_a">
        <failure message="assert 1 == 2">tests\\test_io.py:7: AssertionError</failure>
        </testcase></testsuite></testsuites>"""),
        encoding="utf-8",
    )
    tests = report.read_tests(tmp_path, {})
    assert (tests.failures[0].path, tests.failures[0].line) == ("tests/test_io.py", 7)


def test_python_rows_break_once_so_they_sit_close(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    text = rendered(given_run(tmp_path, monkeypatch, failing=True))
    rows = [x for x in text.splitlines() if x.startswith("<kbd>🐍")]
    # `<br>` plus the newline renders as two breaks on GitHub; a trailing backslash is one
    assert [r.endswith("\\") for r in rows] == [True, False]
    assert "<br>" not in "".join(rows)


@pytest.mark.parametrize(
    ("failing", "passed", "verdict"), [(True, False, "Not ready to merge"), (False, True, "Ready")]
)
def test_the_verdict_step_fails_the_job_when_the_run_failed(
    tmp_path: Path, monkeypatch: MonkeyPatch, failing: bool, passed: bool, verdict: str
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=failing)
    monkeypatch.setenv("REPORT_DIR", str(run))
    with open(tmp_path / "out.md", "w", encoding="utf-8") as out:
        monkeypatch.setattr(sys, "stdout", out)
        report.main()
    assert (run / "passed").exists() is passed
    assert (run / "verdict.txt").read_text(encoding="utf-8").startswith(verdict)


# The projects pick their formatter and type checker: each tool's own output, as measured
MYPY = (
    '{"file": "src/svclib/io.py", "line": 3, "column": 9, "end_line": 3, "end_column": 12, '
    '"message": "Incompatible types in assignment", "hint": null, '
    '"code": "assignment", "severity": "error"}\n'
)
PYRIGHT = {
    "generalDiagnostics": [
        {
            "file": "{root}/src/svclib/io.py",
            "severity": "error",
            "message": "Type is not assignable",
            "range": {"start": {"line": 2, "character": 9}, "end": {"line": 2, "character": 12}},
            "rule": "reportAssignmentType",
        },
        {
            "file": "{root}/src/svclib/io.py",
            "severity": "warning",
            "message": "Import is not accessed",
            "range": {"start": {"line": 0, "character": 7}, "end": {"line": 0, "character": 9}},
            "rule": "reportUnusedImport",
        },
    ]
}


def with_tools(run: Path, root: Path, files: dict[str, str]) -> Path:
    lint = run / "data" / "report-lint"
    for name in ("format.json", "ty.json"):
        (lint / name).unlink()
    for name, text in files.items():
        # the tools write the absolute path: escaped in JSON, as it is (backslashes on Windows) in text
        where = json.dumps(str(root))[1:-1] if name.endswith(".json") else str(root)
        (lint / name).write_text(text.replace("{root}", where), encoding="utf-8")
    return run


@pytest.mark.parametrize("checker", ["pyright", "basedpyright"])
def test_pyright_errors_are_counted_warnings_are_not(
    tmp_path: Path, monkeypatch: MonkeyPatch, checker: str
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=True)
    text = rendered(with_tools(run, tmp_path, {f"{checker}.json": json.dumps(PYRIGHT), "format.json": "[]"}))
    assert f"> - **{checker}** 1 issue: `reportAssignmentType` \u00d71" in text
    assert "**ty**" not in text
    assert "src/svclib/io.py#L3" in text


def test_mypy_lines_are_read_one_by_one(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=True)
    text = rendered(with_tools(run, tmp_path, {"mypy.json": MYPY, "format.json": "[]"}))
    assert "> - **mypy** 1 issue: `assignment` \u00d71" in text
    assert "https://mypy.readthedocs.io/en/stable/error_code_list.html#code-assignment" in text


def test_a_clean_type_checker_is_listed_as_clean(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=True)
    text = rendered(with_tools(run, tmp_path, {"mypy.json": "", "format.json": "[]"}))
    assert "> - **mypy** clean" in text


def test_black_files_to_reformat(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=True)
    black = (
        "would reformat {root}/src/svclib/io.py\n\n"
        "Oh no! \U0001f4a5 \U0001f494 \U0001f4a5\n1 file would be reformatted.\n"
    )
    text = rendered(with_tools(run, tmp_path, {"black.txt": black, "ty.json": "[]"}))
    assert "> - **black** 1 file to reformat" in text
    assert "ruff format" not in text


def test_a_lint_job_failing_with_nothing_to_read_is_a_failed_job(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    lint = run / "data" / "report-lint"
    (lint / "ruff.json").write_text("[]", encoding="utf-8")
    jobs = run / "jobs.jsonl"
    lines = [json.loads(x) for x in jobs.read_text(encoding="utf-8").splitlines()]
    for job in lines:
        if job["name"].endswith("lint"):
            job["conclusion"] = "failure"
    jobs.write_text("".join(json.dumps(j) + "\n" for j in lines), encoding="utf-8")
    text = rendered(run)
    assert text.startswith("## \u274c Not ready to merge: lint failed")
    assert "#### Other jobs failed" in text
    assert "clean" not in text


def given_macos_cancelled(run: Path, runner: str) -> None:
    # what GitHub's jobs API gives a job it never found a runner for: cancelled, runner_name ""
    jobs = run / "jobs.jsonl"
    lines = [json.loads(x) for x in jobs.read_text(encoding="utf-8").splitlines()]
    for job in lines:
        if job["name"].endswith("(3.14, macos)"):
            job.update(conclusion="cancelled", runner_name=runner)
    jobs.write_text("".join(json.dumps(j) + "\n" for j in lines), encoding="utf-8")
    shutil.rmtree(run / "data/report-tests-3.14-macos", ignore_errors=True)


def test_a_cell_github_gave_no_runner_is_not_a_failure(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    given_macos_cancelled(run, runner="")
    measured = report.read(run)
    text = report.render(measured)
    assert text.startswith(
        "## \u274c Not ready to merge: 3.14 macOS didn't run (GitHub had no runner for it)\n"
    )
    assert "failed" not in text.split("\n", 1)[0]
    assert report.chip("orange", "macOS") in text
    assert "#### Tests · all passed on 5 of 6 cells" in text
    assert "didn't run: GitHub had no runner for it; re-run the job" in text
    # the required check still fails: nothing was tested there
    assert not report.verdict(measured).startswith("\u2705")


def test_a_cancelled_cell_that_had_a_runner_still_failed(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    given_macos_cancelled(run, runner="GitHub Actions 1000")  # timed out or cancelled while running
    text = rendered(run)
    assert "1 of 6 test cells failed" in text and "didn't run" not in text


def test_a_clean_lint_names_the_tools_that_ran(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    (run / "data" / "report-lint" / "ruff.json").write_text("[]", encoding="utf-8")
    text = rendered(run)
    assert "> - **Lint** ruff, ruff format and ty clean" in text
    text = rendered(with_tools(run, tmp_path, {"mypy.json": "", "black.txt": ""}))
    assert "> - **Lint** ruff, black and mypy clean" in text


def test_the_docs_state_and_preview_come_from_the_callers_needs(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    monkeypatch.setenv("HEAD_REPO", "acme/svclib")
    needs = {
        "checks": {"result": "success", "outputs": {}},
        "docs": {"result": "success", "outputs": {"state": "build", "url": "https://p/pr-3/"}},
    }
    monkeypatch.setenv("NEEDS", json.dumps(needs))
    assert "[Preview of this pull request's docs](https://p/pr-3/)" in rendered(run)
    needs["docs"]["outputs"] = {"state": "unchanged", "url": ""}
    monkeypatch.setenv("NEEDS", json.dumps(needs))
    assert "No docs changes in this pull request: not built." in rendered(run)


def test_a_pull_request_says_how_to_try_it(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    monkeypatch.setenv("HEAD_REPO", "someone/svclib-fork")
    monkeypatch.setenv("PREVIEW_URL", "https://acme.github.io/svclib/pr-preview/pr-12/")
    monkeypatch.setenv("DOCS", "build")
    text = rendered(run)
    source = f"git+https://github.com/someone/svclib-fork@ae51d82{'0' * 33}"
    assert f'pip install "{source}"' in text
    assert f'uv add "{source}"' in text
    assert "[Preview of this pull request's docs](https://acme.github.io/svclib/pr-preview/pr-12/)" in text
    # how to try it, then the docs, then the verdict and the rest
    order = [
        text.index(s)
        for s in ("#### Try this pull request", "#### 📖 Docs", "## ✅ Ready to merge", "#### Tests")
    ]
    assert order == sorted(order)
    assert text.count("#### Try this pull request") == 1


def test_no_docs_card_without_docs(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    monkeypatch.setenv("HEAD_REPO", "acme/svclib")
    text = rendered(run)
    assert text.startswith("#### Try this pull request")
    assert "Docs" not in text


def test_a_pull_request_without_docs_changes_says_they_were_not_built(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    monkeypatch.setenv("HEAD_REPO", "acme/svclib")
    monkeypatch.setenv("DOCS", "unchanged")
    assert "#### 📖 Docs\nNo docs changes in this pull request: not built." in rendered(run)


def test_a_failing_docs_build_is_linked_in_the_docs_card(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    monkeypatch.setenv("HEAD_REPO", "acme/svclib")
    monkeypatch.setenv("DOCS", "build")
    jobs = run / "jobs.jsonl"
    url = f"{REPO}/actions/runs/7/job/docs"
    failed = {"name": "docs / site", "conclusion": "failure", "html_url": url}
    jobs.write_text(jobs.read_text(encoding="utf-8") + "\n" + json.dumps(failed), encoding="utf-8")
    assert f"#### 📖 Docs\n❌ [The docs build failed]({url})" in rendered(run)


LOADER = "https://raw.githubusercontent.com/k/k/abc/loader.svg"
RUN = f"{REPO}/actions/runs/99"


def while_running(monkeypatch: MonkeyPatch, docs: str, **env: str) -> str:
    for name, value in {
        "GITHUB_REPOSITORY": "acme/svclib",
        "GITHUB_RUN_ID": "99",
        "HEAD_REPO": "acme/svclib",
        "HEAD_SHA": "f" * 40,
        "LOADER_URL": LOADER,
        "DOCS": docs,
        **env,
    }.items():
        monkeypatch.setenv(name, value)
    text: str = report.render_start()
    return text


def test_the_comment_while_the_run_goes(monkeypatch: MonkeyPatch) -> None:
    text = while_running(monkeypatch, "build")
    order = [text.index(s) for s in ("#### Try this pull request", "#### 📖 Docs", "#### Checks")]
    assert order == sorted(order)
    # one loader for everything that loads, each text linking to what it waits for; the docs job
    # doesn't exist yet as the run starts: the run until then
    loader = f'<img src="{LOADER}" width="14" height="14" alt="">'
    assert f"{loader} [Building the docs preview…]({RUN})" in text
    assert f"{loader} [Checks running…]({RUN})" in text
    assert "⏳" not in text


@pytest.mark.parametrize(
    ("docs", "env", "line"),
    [
        ("build", {"DOCS_URL": f"{RUN}/job/5"}, f"[Building the docs preview…]({RUN}/job/5)"),
        (
            "built",
            {"PREVIEW_URL": "https://p/pr-1/"},
            "[Preview of this pull request's docs](https://p/pr-1/)",
        ),
        ("failed", {"DOCS_URL": f"{RUN}/job/5"}, f"❌ [The docs build failed]({RUN}/job/5)"),
        ("unchanged", {}, "No docs changes in this pull request: not built."),
    ],
)
def test_the_docs_as_they_go(monkeypatch: MonkeyPatch, docs: str, env: dict[str, str], line: str) -> None:
    text = while_running(monkeypatch, docs, **env)
    assert "#### 📖 Docs\n" in text
    assert line in text
    assert "Checks running…" in text


def test_no_docs_section_without_docs(monkeypatch: MonkeyPatch) -> None:
    assert "Docs" not in while_running(monkeypatch, "")


@pytest.mark.parametrize(
    ("changed", "config", "built"),
    [
        (["docs/index.md"], "", True),
        (["zensical.toml"], "", True),
        (["src/x/core.py"], "", False),
        (["src/x/core.py"], "[project.plugins.mkdocstrings]\n", True),
        (["src/x/core.py"], "[project.plugins.api-autonav]\n", True),
        (["src/x/core.py"], "[[project.plugins]]\nmkdocstrings = {}\n", True),
        (["src/x/core.py"], "[project.plugins.search]\n", False),
        (["pages/index.md", "docs/index.md"], 'docs_dir = "pages"\n', True),
        (["docs/index.md"], "docs_dir = './pages/'  # ours\n", False),
        (["README.md", "tests/test_x.py"], "", False),
    ],
)
def test_which_changes_build_the_docs(changed: list[str], config: str, built: bool) -> None:
    assert report.docs_changed(changed, '[project]\nsite_name = "x"\n' + config) is built


def test_a_push_has_nothing_to_try(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("HEAD_REPO", "")
    assert "Try this pull request" not in rendered(run)


def test_a_failing_docs_build_is_not_the_package_build(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = given_run(tmp_path, monkeypatch, failing=False)
    jobs = run / "jobs.jsonl"
    url = f"{REPO}/actions/runs/7/job/docs"
    jobs.write_text(
        jobs.read_text(encoding="utf-8")
        + "\n"
        + json.dumps({"name": "docs / site", "conclusion": "failure", "html_url": url}),
        encoding="utf-8",
    )
    text = rendered(run)
    assert text.startswith("## \u274c Not ready to merge: docs / site failed")
    assert f"- [docs / site]({url})" in text
    assert "[Build]" not in text.split("#### Other jobs failed")[0]
