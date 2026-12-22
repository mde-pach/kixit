import tomllib

import pytest
from conftest import pyproject
from fakes import FakeGitHub, FakeIndex, FixedPins, MemoryFiles, ScriptedPrompter

from kixit.app import setup
from kixit.core.plan import Kind
from kixit.core.ports import Repository
from kixit.recipes.python_lib import classifiers as cls
from kixit.recipes.python_lib.recipe import OUTLINE, OWNED, PythonLib

RECIPE = PythonLib()
REPO = Repository("someone", "demo", "main")
CI = OWNED["ci"]
INDEPENDENT = pyproject(cls.OS_INDEPENDENT)
# First run on a project that declares its OSes: keep them, no services, no setup command.
DEFAULTS: tuple[object, ...] = (["linux", "windows", "macos"], [], "")


def run(
    files: MemoryFiles,
    *answers: object,
    customise: bool = False,
    github: FakeGitHub | None = None,
    on_pypi: bool | None = None,
) -> setup.Planned:
    ctx = setup.Context(
        files, REPO, github, FixedPins(), ScriptedPrompter(*answers), "0.1.0", FakeIndex(on_pypi)
    )
    inspection = setup.inspect(RECIPE, ctx)
    assert not inspection.blocked, inspection.findings
    planned = setup.plan(RECIPE, ctx, inspection, customise)
    setup.apply_files(planned.plan, files)
    return planned


PYTHONS = "      pythons: ${{ inputs.pythons }}"


def given(ci: str) -> list[str]:
    """The lines kixit wrote after `pythons:` in the checks job's `with:`."""
    lines = ci.splitlines()
    start = lines.index(PYTHONS) + 1
    return lines[start : lines.index("", start)]


def with_given(ci: str, lines: list[str]) -> str:
    return ci.replace("\n".join([PYTHONS, *given(ci)]), "\n".join([PYTHONS, *lines]))


def kinds(planned: setup.Planned) -> dict[str, Kind]:
    return {c.path: c.kind for c in planned.plan.file_changes}


def test_first_run_creates_the_workflows() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    planned = run(files, *DEFAULTS)
    assert planned.first_run
    assert kinds(planned) == {
        OWNED["ci"]: Kind.CREATE,
        OWNED["release"]: Kind.CREATE,
        OWNED["versions"]: Kind.CREATE,
        OWNED["dependabot"]: Kind.CREATE,
        "pyproject.toml": Kind.UPDATE,
    }
    # nothing configured: the linter and the type checker the CI runs are written into the project
    assert files.files["pyproject.toml"] == INDEPENDENT + "\n[tool.ruff]\n\n[tool.ty]\n"
    ci = files.files[CI]
    assert f"mde-pach/kixit/.github/workflows/python-checks.yml@{'a' * 40} # v0.1.0" in ci


def test_kixit_leaves_no_trace_but_the_calls_to_its_workflows() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, "mkdocs.yml": "site_name: demo\n"})
    run(files, ["linux", "windows", "macos"], ["compose", "testcontainers"], "compose.yaml", "make db")
    for path, text in files.files.items():
        if path.startswith(".github/"):
            assert "kixit" not in text.replace("mde-pach/kixit", ""), path


def test_second_run_changes_nothing_and_asks_nothing() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, *DEFAULTS)
    prompter = ScriptedPrompter()
    ctx = setup.Context(files, REPO, None, FixedPins(), prompter, "0.1.0")
    planned = setup.plan(RECIPE, ctx, setup.inspect(RECIPE, ctx), customise=False)
    assert not planned.first_run
    assert not planned.plan.has_changes
    assert prompter.asked == []


def test_docs_workflow_only_with_mkdocs() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, "mkdocs.yml": "site_name: demo\n"})
    assert kinds(run(files, *DEFAULTS))[OWNED["docs"]] is Kind.CREATE


def test_docs_workflow_removed_when_mkdocs_goes_away() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, "mkdocs.yml": "site_name: demo\n"})
    run(files, *DEFAULTS)
    files.remove("mkdocs.yml")
    assert kinds(run(files))[OWNED["docs"]] is Kind.REMOVE
    assert OWNED["docs"] not in files.files


def test_changelog_feeds_release_notes() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, "CHANGELOG.md": "# Changelog\n"})
    run(files, *DEFAULTS)
    assert "changelog: 'CHANGELOG.md'" in files.files[OWNED["release"]]


def test_service_answers_are_written_into_the_answers_block() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    services = '{"redis": {"image": "redis:7", "ports": ["6379:6379"]}}'
    run(
        files,
        ["linux", "windows", "macos"],
        ["compose", "testcontainers", "services"],
        "compose.yaml",
        "not json",  # rejected, asked again
        services,
        "make db",
    )
    block = given(files.files[CI])
    assert block == [
        "      compose-file: 'compose.yaml'",
        "      docker: true",
        """      services: '{"redis":{"image":"redis:7","ports":["6379:6379"]}}'""",
        "      setup: 'make db'",
        *OUTLINE,
    ]
    assert kinds(run(files)) == {}  # the outline comment is stable


def test_linux_only_libraries_get_no_outline() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, ["linux"], ["testcontainers"], "")
    assert given(files.files[CI]) == ["      docker: true"]


def test_no_services_no_outline() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, *DEFAULTS)
    assert given(files.files[CI]) == []


def test_hand_edits_inside_the_answers_block_are_kept() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, *DEFAULTS)
    files.files[CI] = with_given(files.files[CI], ["      setup: 'it''s mine'"])
    assert kinds(run(files)) == {}
    assert given(files.files[CI]) == ["      setup: 'it''s mine'"]


def test_answers_are_read_back_whatever_the_quoting() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, *DEFAULTS)
    files.files[CI] = with_given(files.files[CI], ['      setup: "make db"', "      docker: true"])
    run(files)
    assert given(files.files[CI]) == ["      docker: true", "      setup: 'make db'", *OUTLINE]


def test_a_ci_yml_not_calling_kixit_is_a_first_run() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, CI: "name: ci\non: push\njobs: {}\n"})
    planned = run(files, *DEFAULTS)
    assert planned.first_run
    assert [c.reason for c in planned.plan.file_changes if c.path == CI] == [
        "replaces a file kixit didn't write"
    ]


def test_hand_edits_outside_the_answers_block_are_replaced() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, *DEFAULTS)
    original = files.files[CI]
    files.files[CI] = original.replace("needs: [start, checks, build]", "needs: [checks]")
    assert kinds(run(files)) == {CI: Kind.UPDATE}
    assert files.files[CI] == original


def test_customise_asks_again_with_the_previous_answers_as_defaults() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, ["linux", "windows", "macos"], [], "make db")
    prompter_answers: tuple[object, ...] = ()  # every question takes its default
    planned = run(files, *prompter_answers, customise=True)
    assert kinds(planned) == {}
    assert given(files.files[CI]) == ["      setup: 'make db'"]


def test_picking_oses_edits_the_classifiers() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    planned = run(files, ["linux", "macos"], [], "")
    assert kinds(planned)["pyproject.toml"] is Kind.UPDATE
    items = tomllib.loads(files.files["pyproject.toml"])["project"]["classifiers"]
    assert cls.oses(items) == ["linux", "macos"]


def test_no_os_declared_is_asked_even_without_customise() -> None:
    files = MemoryFiles({"pyproject.toml": pyproject()})
    run(files, *DEFAULTS)  # first run
    files.files["pyproject.toml"] = pyproject()  # someone removed the OS classifiers again
    planned = run(files, ["windows"])
    assert kinds(planned) == {"pyproject.toml": Kind.UPDATE}
    assert cls.OS_CLASSIFIERS["windows"] in files.files["pyproject.toml"]


def test_foreign_workflows_are_kept_unless_chosen() -> None:
    other = ".github/workflows/tests.yml"
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, other: "name: tests\n"})
    planned = run(files, *DEFAULTS, [])
    assert other not in kinds(planned)
    assert other in files.files


def test_foreign_workflows_removed_when_chosen() -> None:
    other = ".github/workflows/tests.yml"
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, other: "name: tests\n"})
    planned = run(files, *DEFAULTS, [other])
    change = next(c for c in planned.plan.file_changes if c.path == other)
    assert (change.kind, change.reason) == (Kind.REMOVE, "you chose to remove it")
    assert other not in files.files


def test_replacing_a_hand_written_ci_yml_says_so() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, CI: "name: ci\n"})
    planned = run(files, *DEFAULTS)
    change = next(c for c in planned.plan.file_changes if c.path == CI)
    assert (change.kind, change.reason) == (Kind.UPDATE, "replaces a file kixit didn't write")


@pytest.mark.parametrize(
    ("files", "label"),
    [
        # metadata kept somewhere else: a second copy in [project] would contradict it
        ({"pyproject.toml": "[tool.poetry]\nname = 'x'\n"}, "Package"),
        ({"pyproject.toml": "[tool.flit.metadata]\nmodule = 'x'\n"}, "Package"),
        ({"pyproject.toml": "[tool.uv.workspace]\nmembers = ['x']\n"}, "Package"),
        ({"setup.py": "from setuptools import setup\n"}, "Package"),
        ({"setup.cfg": "[metadata]\nname = x\n"}, "Package"),
        ({"src/a/__init__.py": "", "src/b/__init__.py": ""}, "Package"),
        ({"pyproject.toml": "[build-system]\nbuild-backend = 'maturin'\n"}, "Package"),
        ({"pyproject.toml": "[project]\nname = 'x'\ndynamic = ['classifiers']\n"}, "Pythons"),
        ({"pyproject.toml": "[project]\nname = 'x'\nrequires-python = '<3'\n"}, "Pythons"),
        (
            {"pyproject.toml": INDEPENDENT.replace('"uv_build"\n', '"maturin"\n')},
            "Package",
        ),
    ],
)
def test_blocked_projects(files: dict[str, str], label: str) -> None:
    inspection = RECIPE.inspect(MemoryFiles(files), None)
    assert inspection.blocked
    assert any(f.label == label and f.level == "block" for f in inspection.findings)
    # a refused project isn't told what would be asked or added
    assert not [f for f in inspection.findings if f.level == "note"]


def test_settings_only_lists_what_differs() -> None:
    github = FakeGitHub({"environment-pypi": "v* tags only", "actions-open-prs": "off"})
    planned = run(MemoryFiles({"pyproject.toml": INDEPENDENT}), *DEFAULTS, github=github)
    assert [s.key for s in planned.plan.setting_changes] == ["ruleset-required", "actions-open-prs"]


def test_pages_setting_only_with_docs() -> None:
    files = MemoryFiles({"pyproject.toml": INDEPENDENT, "mkdocs.yml": "site_name: demo\n"})
    planned = run(files, *DEFAULTS, github=FakeGitHub({}))
    assert "pages-gh-pages" in [s.key for s in planned.plan.setting_changes]


def test_one_failing_setting_does_not_stop_the_others() -> None:
    github = FakeGitHub({}, failing=frozenset({"ruleset-required"}))
    planned = run(MemoryFiles({"pyproject.toml": INDEPENDENT}), *DEFAULTS, github=github)
    results = setup.apply_settings(planned.plan, github, REPO)
    assert [(s.key, e is not None) for s, e in results] == [
        ("environment-pypi", False),
        ("ruleset-required", True),
        ("actions-open-prs", False),
    ]
    assert github.applied == ["environment-pypi", "actions-open-prs"]


def test_dependabot_skips_the_cooldown_for_kixit_only() -> None:
    import yaml

    files = MemoryFiles({"pyproject.toml": INDEPENDENT})
    run(files, *DEFAULTS)
    update = yaml.safe_load(files.files[OWNED["dependabot"]])["updates"][0]
    assert update["cooldown"] == {"default-days": 7, "exclude": ["mde-pach/kixit*"]}


def next_step(on_pypi: bool | None) -> tuple[str, str]:
    planned = run(MemoryFiles({"pyproject.toml": INDEPENDENT}), *DEFAULTS, on_pypi=on_pypi)
    (step,) = RECIPE.next_steps(planned.inspection, planned.answers, REPO.slug)
    return step.title, "\n".join(step.lines)


PREFILLED = (
    "https://pypi.org/manage/project/demo/settings/publishing/?provider=github&owner=someone"
    "&repository=demo&workflow_filename=release.yml&environment=pypi"
)


def test_a_project_already_on_pypi_gets_the_prefilled_page() -> None:
    title, text = next_step(True)
    assert "publish to PyPI" in title
    assert PREFILLED in text
    assert "pending" not in text


def test_a_new_project_gets_the_values_for_a_pending_publisher() -> None:
    title, text = next_step(False)
    assert "create demo on PyPI" in title
    assert "PyPI project name  demo" in text and "Environment name   pypi" in text
    assert "expires after 30 days" in text
    assert PREFILLED not in text


def test_when_pypi_cant_be_reached_both_ways_are_given() -> None:
    _, text = next_step(None)
    assert "PyPI project name  demo" in text and PREFILLED in text
