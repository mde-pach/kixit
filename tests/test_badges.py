"""python-lib writes CI, Python, OS and License badges under the README's title, from the classifiers."""

from conftest import pyproject
from fakes import MemoryFiles
from test_setup import DEFAULTS, run

from kixit.core.plan import Kind
from kixit.recipes.python_lib import classifiers as cls

CI = (
    "[![CI](https://github.com/someone/demo/actions/workflows/ci.yml/badge.svg)]"
    "(https://github.com/someone/demo/actions/workflows/ci.yml)"
)
PYTHON = "![Python](https://img.shields.io/badge/python-3.12%20to%203.13-blue)"
OS = "![OS](https://img.shields.io/badge/os-linux%20%7C%20windows%20%7C%20macos-blue)"
LICENSE = "![License](https://img.shields.io/github/license/someone/demo)"


def project(readme: str) -> MemoryFiles:
    return MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT), "README.md": readme})


def readme_change(files: MemoryFiles) -> Kind | None:
    planned = run(files, *DEFAULTS)
    return next((c.kind for c in planned.plan.file_changes if c.path == "README.md"), None)


def test_without_kixit_the_readme_has_no_badges() -> None:
    files = project("# demo\n\nA demo.\n")
    assert "badge" not in (files.read("README.md") or "")


def test_the_first_run_writes_them_under_the_title() -> None:
    files = project("# demo\nA demo.\n")
    assert readme_change(files) is Kind.UPDATE
    assert files.read("README.md") == f"# demo\n\n{CI}\n{PYTHON}\n{OS}\n{LICENSE}\n\nA demo.\n"


def test_running_again_changes_nothing() -> None:
    files = project("# demo\n\nA demo.\n")
    run(files, *DEFAULTS)
    assert readme_change(files) is None


def test_they_follow_the_classifiers() -> None:
    files = project("# demo\n\nA demo.\n")
    run(files, *DEFAULTS)
    text = files.read("pyproject.toml") or ""
    files.write(
        "pyproject.toml",
        text.replace(
            '    "Programming Language :: Python :: 3.13",\n',
            '    "Programming Language :: Python :: 3.13",\n    "Programming Language :: Python :: 3.14",\n',
        ).replace(
            cls.OS_INDEPENDENT,
            f'{cls.OS_CLASSIFIERS["linux"]}",\n    "{cls.OS_CLASSIFIERS["macos"]}',
        ),
    )
    assert readme_change(files) is Kind.UPDATE
    readme = files.read("README.md") or ""
    assert "python-3.12%20to%203.14-blue" in readme
    assert "os-linux%20%7C%20macos-blue" in readme
    assert readme.count("![Python]") == 1


def test_the_project_badges_stay_where_they_are() -> None:
    own = "![ty](https://img.shields.io/badge/ty-0.0.41-green)"
    files = project(f"# demo\n\n{own}\n{PYTHON.replace('3.13', '3.11')}\n\nA demo.\n")
    run(files, *DEFAULTS)
    assert files.read("README.md") == f"# demo\n\n{own}\n{CI}\n{PYTHON}\n{OS}\n{LICENSE}\n\nA demo.\n"


def test_a_badge_sharing_a_line_with_the_project_ones_is_replaced_alone() -> None:
    own = "![ty](https://img.shields.io/badge/ty-0.0.41-green)"
    files = project(f"# demo\n\n{own} {LICENSE}\n\nA demo.\n")
    run(files, *DEFAULTS)
    assert files.read("README.md") == f"# demo\n\n{CI}\n{PYTHON}\n{OS}\n{LICENSE}\n{own}\n\nA demo.\n"


def test_no_readme_no_badges() -> None:
    files = MemoryFiles({"pyproject.toml": pyproject(cls.OS_INDEPENDENT)})
    run(files, *DEFAULTS)
    assert files.read("README.md") is None


def test_a_hand_written_license_shield_is_replaced_not_doubled() -> None:
    files = project("# demo\n\n![License](https://img.shields.io/badge/license-MIT-blue)\n\nA demo.\n")
    run(files, *DEFAULTS)
    assert files.read("README.md") == f"# demo\n\n{CI}\n{PYTHON}\n{OS}\n{LICENSE}\n\nA demo.\n"
