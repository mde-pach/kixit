import tomllib

import pytest
from conftest import pyproject

from kixit.recipes.python_lib import classifiers as cls

LINUX, WINDOWS, MACOS = (cls.OS_CLASSIFIERS[o] for o in ("linux", "windows", "macos"))


def test_pythons_are_sorted_numerically() -> None:
    items = [f"Programming Language :: Python :: 3.{m}" for m in (13, 9, 10)]
    assert cls.pythons(items) == ["3.9", "3.10", "3.13"]


def test_pythons_ignore_major_only_and_implementation_classifiers() -> None:
    items = [
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3 :: Only",
        "Programming Language :: Python :: Implementation :: CPython",
        "Programming Language :: Python :: 3.12",
    ]
    assert cls.pythons(items) == ["3.12"]


def test_os_independent_means_every_os() -> None:
    assert cls.oses([cls.OS_INDEPENDENT]) == ["linux", "windows", "macos"]


def test_os_subclassifiers_count_for_their_family() -> None:
    assert cls.oses(["Operating System :: Microsoft :: Windows :: Windows 11"]) == ["windows"]


def test_no_os_classifier_means_none_declared() -> None:
    assert cls.oses(["Programming Language :: Python :: 3.12"]) == []


@pytest.mark.parametrize(
    ("wanted", "expected"),
    [
        (("linux",), [LINUX]),
        (("linux", "macos"), [LINUX, MACOS]),
        (("macos", "windows", "linux"), [cls.OS_INDEPENDENT]),
    ],
)
def test_with_oses_writes_the_os_classifiers(wanted: tuple[str, ...], expected: list[str]) -> None:
    text = cls.with_oses(pyproject(WINDOWS), wanted)
    items = tomllib.loads(text)["project"]["classifiers"]
    assert [c for c in items if c.startswith("Operating System")] == expected
    assert [c for c in items if not c.startswith("Operating System")] == [
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
    ]


def test_with_oses_only_touches_the_classifiers_array() -> None:
    before = pyproject(WINDOWS)
    after = cls.with_oses(before, ("linux",))
    changed = [line for line in after.splitlines() if line not in before.splitlines()]
    assert changed == [f'    "{LINUX}",']


def test_with_oses_adds_the_array_when_missing() -> None:
    text = '[project]\nname = "demo"\n\n[tool.x]\na = 1\n'
    after = tomllib.loads(cls.with_oses(text, ("linux",)))
    assert after["project"]["classifiers"] == [LINUX]
    assert after["tool"]["x"] == {"a": 1}


def test_with_oses_ignores_classifiers_outside_project() -> None:
    text = '[tool.other]\nclassifiers = ["x"]\n\n[project]\nname = "demo"\nclassifiers = [\n    "A",\n]\n'
    after = tomllib.loads(cls.with_oses(text, ("macos",)))
    assert after["tool"]["other"]["classifiers"] == ["x"]
    assert after["project"]["classifiers"] == ["A", MACOS]
