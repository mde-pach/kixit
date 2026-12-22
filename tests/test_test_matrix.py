"""The test matrix python-checks.yml plans: every Python on one system, the newest on the others."""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

CHECKS = Path(__file__).parents[1] / ".github/workflows/python-checks.yml"


def plan_script() -> str:
    lines = CHECKS.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if "python3 - <<'EOF'" in line)
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "EOF")
    return textwrap.dedent("\n".join(lines[start + 1 : end]))


def planned(tmp_path: Path, classifiers: list[str], pythons: str = "") -> set[tuple[str, str]]:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "demo"\nclassifiers = {json.dumps(classifiers)}\n', encoding="utf-8"
    )
    output = tmp_path / "output"
    subprocess.run(
        [sys.executable, "-c", plan_script()],
        cwd=tmp_path,
        env={"GITHUB_OUTPUT": str(output), "PYTHONS": pythons},
        check=True,
        capture_output=True,
    )
    values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
    return {(c["python"], c["os"]) for c in json.loads(values["matrix"])["include"]}


PY = [f"Programming Language :: Python :: 3.{n}" for n in (12, 13, 14)]


@pytest.mark.parametrize(
    ("systems", "expected"),
    [
        (
            ["Operating System :: OS Independent"],
            {("3.12", "linux"), ("3.13", "linux"), ("3.14", "linux"), ("3.14", "windows"), ("3.14", "macos")},
        ),
        ([], {("3.12", "linux"), ("3.13", "linux"), ("3.14", "linux")}),
        # no Linux: the whole matrix on the first system declared
        (
            ["Operating System :: MacOS", "Operating System :: Microsoft :: Windows"],
            {("3.12", "windows"), ("3.13", "windows"), ("3.14", "windows"), ("3.14", "macos")},
        ),
    ],
    ids=["all systems", "linux only", "no linux"],
)
def test_every_python_on_one_system_the_newest_on_the_others(
    tmp_path: Path, systems: list[str], expected: set[tuple[str, str]]
) -> None:
    assert planned(tmp_path, PY + systems) == expected


def test_versions_given_by_the_weekly_scan_follow_the_same_rule(tmp_path: Path) -> None:
    independent = ["Operating System :: OS Independent"]
    assert planned(tmp_path, PY + independent, '["3.15"]') == {
        ("3.15", "linux"),
        ("3.15", "windows"),
        ("3.15", "macos"),
    }
