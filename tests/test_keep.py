"""What a library changes in the workflow files survives the setup being run again."""

import yaml
from conftest import pyproject
from fakes import MemoryFiles
from test_setup import DEFAULTS, INDEPENDENT, kinds, run

from kixit.core.plan import Kind
from kixit.recipes.python_lib import classifiers as cls
from kixit.recipes.python_lib.recipe import OWNED

CI = OWNED["ci"]
BENCH = """\
  # the library's benchmarks, shown in the report
  bench:
    runs-on: ubuntu-latest
    permissions: {contents: read}
    steps:
      - run: echo bench  # a comment of theirs
"""


def _written() -> MemoryFiles:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, *DEFAULTS)
    return files


def _jobs(text: str) -> dict[str, dict[str, object]]:
    jobs: dict[str, dict[str, object]] = yaml.safe_load(text)["jobs"]
    return jobs


def test_the_librarys_own_job_is_kept_before_the_report_and_in_its_needs() -> None:
    files = _written()
    files.files[CI] = (
        files.files[CI]
        .replace("  # the check to require", BENCH + "\n  # the check to require")
        .replace("needs: [checks, build, docs]", "needs: [checks, build, docs, bench]")
    )
    edited = files.files[CI]
    assert kinds(run(files)) == {}
    assert files.files[CI] == edited
    jobs = list(_jobs(files.files[CI]))
    assert jobs.index("bench") == jobs.index("report") - 1


def test_a_job_left_out_of_the_reports_needs_stays_out() -> None:
    files = _written()
    files.files[CI] = files.files[CI].replace(
        "  # the check to require", BENCH + "\n  # the check to require"
    )
    run(files)
    assert _jobs(files.files[CI])["report"]["needs"] == ["checks", "build", "docs"]


def test_a_part_switched_off_stays_off() -> None:
    files = _written()
    files.files[CI] = files.files[CI].replace(
        "  docs:\n    uses:", "  docs:\n    if: false  # no docs site for this one\n    uses:"
    )
    edited = files.files[CI]
    assert kinds(run(files)) == {}
    assert files.files[CI] == edited


def test_with_values_the_part_doesnt_set_are_kept_and_answers_are_not() -> None:
    files = _written()
    files.files[CI] = files.files[CI].replace(
        "      pythons: ${{ inputs.pythons }}\n",
        "      pythons: ${{ inputs.pythons }}\n      future-option: 'yes'\n",
    )
    run(files)
    checks = _jobs(files.files[CI])["checks"]
    assert checks["with"] == {"pythons": "${{ inputs.pythons }}", "future-option": "yes"}


def test_a_with_value_on_a_part_without_one_gets_its_own_block() -> None:
    files = _written()
    files.files[CI] = (
        files.files[CI]
        .replace("python-build.yml", "python-build.yml")
        .replace("  build:\n    uses:", "  build:\n    with: {smoke: false}\n    uses:")
    )
    run(files)
    assert _jobs(files.files[CI])["build"]["with"] == {"smoke": False}


def test_a_part_replaced_by_the_library_is_kept() -> None:
    files = _written()
    text = files.files[CI]
    start = text.index("  docs:\n")
    end = text.index("\n\n", start)
    files.files[CI] = (
        text[:start] + "  docs:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make docs" + text[end:]
    )
    edited = files.files[CI]
    assert kinds(run(files)) == {}
    assert files.files[CI] == edited


def test_earlier_parts_and_retired_workflows_go() -> None:
    # what the setup wrote before the parts were fixed: start and preview jobs, docs.yml, python-versions.yml
    files = MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})
    run(files, *DEFAULTS)
    old = "    uses: mde-pach/kixit/.github/workflows/{}.yml@{} # v0.2.1\n"
    files.files[CI] = files.files[CI].replace(
        "  checks:\n",
        "  start:\n" + old.format("python-start", "b" * 40) + "\n  checks:\n",
    )
    files.write(".github/workflows/docs.yml", "jobs:\n  build:\n" + old.format("docs-build", "b" * 40))
    files.write(
        ".github/workflows/python-versions.yml",
        "jobs:\n  scan:\n" + old.format("python-versions-scan", "b" * 40),
    )
    files.write(".github/workflows/lint-docs.yml", "on: push\njobs:\n  lint:\n    runs-on: ubuntu-latest\n")
    changed = kinds(run(files, []))
    assert changed[".github/workflows/docs.yml"] is Kind.REMOVE
    assert changed[".github/workflows/python-versions.yml"] is Kind.REMOVE
    assert ".github/workflows/lint-docs.yml" in files.files  # not the setup's: asked about, not removed
    assert "start" not in _jobs(files.files[CI])


def test_the_workflows_dont_depend_on_what_the_library_has() -> None:
    # nothing in them follows docs, a changelog or the Pythons: a library gaining one needs no new file
    plain = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(plain, *DEFAULTS)
    rich = MemoryFiles(
        {
            "pyproject.toml": INDEPENDENT,
            "zensical.toml": '[project]\nsite_name = "demo"\n',
            "CHANGELOG.md": "# Changelog\n",
            "uv.lock": "version = 1\n",
        }
    )
    run(rich, *DEFAULTS)
    for key in ("ci", "release", "upkeep"):
        assert plain.files[OWNED[key]] == rich.files[OWNED[key]], key


def test_lines_reading_jobs_that_are_gone_are_dropped() -> None:
    # what earlier versions wrote: docs waited for start, the report read start's and preview's outputs
    files = _written()
    files.files[CI] = (
        files.files[CI]
        .replace("  docs:\n    uses:", "  docs:\n    if: needs.start.outputs.docs == 'build'\n    uses:")
        .replace(
            "      needs: ${{ toJSON(needs) }}\n",
            "      needs: ${{ toJSON(needs) }}\n      preview-url: ${{ needs.preview.outputs.url }}\n",
        )
    )
    run(files)
    jobs = _jobs(files.files[CI])
    assert "if" not in jobs["docs"]
    assert jobs["report"]["with"] == {"needs": "${{ toJSON(needs) }}"}


def test_the_release_job_earlier_versions_wrote_in_full_becomes_the_part() -> None:
    files = _written()
    release = OWNED["release"]
    text = files.files[release]
    start = text.index("  github-release:\n")
    end = text.index("\n\n", start)
    files.files[release] = (
        text[:start]
        + "  github-release:\n    runs-on: ubuntu-latest\n    steps:\n      - run: gh release create"
        + text[end:]
    )
    run(files)
    assert files.files[release] == text
