"""The report's API card: griffe compares the public API with the base branch and the last tag."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / ".github/actions/report/api.py"
GRIFFE = ["uvx", "-q", "--from", "griffe==2.5.0", "--with", "packaging==25.0", "python", str(SCRIPT)]

pytestmark = pytest.mark.skipif(shutil.which("uvx") is None, reason="needs uv")

ORIGINAL = "def parse(text: str) -> int:\n    return len(text)\n\n\ndef _helper() -> None:\n    pass\n"


def git(root: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t"}
    env |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    done = subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=env, encoding="utf-8"
    )
    return done.stdout.strip()


def library(tmp_path: Path, tag: str | None, layout: str = "src/demo") -> Path:
    root = tmp_path / "lib"
    (root / layout).mkdir(parents=True)
    (root / layout / "__init__.py").write_text(ORIGINAL, encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests/__init__.py").write_text("", encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "first")
    if tag:
        git(root, "tag", tag)
    return root


def change(root: Path, text: str, layout: str = "src/demo") -> None:
    (root / layout / "__init__.py").write_text(text, encoding="utf-8")
    git(root, "commit", "-q", "-am", "change")


def compare(root: Path, *, pull_request: bool = True) -> dict[str, object]:
    env = {**os.environ, "BASE_REF": git(root, "rev-parse", "HEAD~1") if pull_request else ""}
    subprocess.run([*GRIFFE, "api.json"], cwd=root, check=True, env=env, capture_output=True)
    result: dict[str, object] = json.loads((root / "api.json").read_text(encoding="utf-8"))
    return result


def test_a_removed_function_breaks_and_makes_the_next_version_major(tmp_path: Path) -> None:
    root = library(tmp_path, "v1.4.2")
    change(root, "def _helper() -> None:\n    pass\n")
    result = compare(root)
    assert result["packages"] == ["demo"]
    breaks = result["pr"]
    assert isinstance(breaks, list)
    (broken,) = breaks
    # removed: the file, without the old commit's line
    assert broken == {"path": "src/demo/__init__.py", "text": "parse: Public object was removed"}
    release = result["release"]
    assert isinstance(release, dict)
    assert (release["tag"], release["next"], release["kind"]) == ("v1.4.2", "v2.0.0", "major")


def test_before_1_0_a_break_is_a_minor_version(tmp_path: Path) -> None:
    root = library(tmp_path, "v0.3.1")
    change(root, "def parse(text: str, strict: bool) -> int:\n    return len(text)\n")
    result = compare(root)
    breaks = result["pr"]
    assert isinstance(breaks, list)
    (broken,) = breaks
    assert broken["path"] == "src/demo/__init__.py:1"  # still there: its line at the head commit
    release = result["release"]
    assert isinstance(release, dict)
    assert (release["next"], release["kind"]) == ("v0.4.0", "minor before 1.0")


def test_an_addition_is_a_minor_version_and_listed(tmp_path: Path) -> None:
    root = library(tmp_path, "v1.4.2", layout="demo")  # flat layout
    change(
        root, ORIGINAL + "\n\nclass Reader:\n    def read(self) -> str:\n        return ''\n", layout="demo"
    )
    result = compare(root)
    assert result["pr"] == []
    release = result["release"]
    assert isinstance(release, dict)
    assert release["added"] == ["demo.Reader", "demo.Reader.read"]
    assert (release["next"], release["kind"]) == ("v1.5.0", "minor")


def test_a_private_change_is_a_patch(tmp_path: Path) -> None:
    root = library(tmp_path, "v1.4.2")
    change(root, ORIGINAL.replace("pass", "return None"))
    release = compare(root, pull_request=False)["release"]
    assert isinstance(release, dict)
    assert (release["next"], release["kind"], release["breaks"], release["added"]) == (
        "v1.4.3",
        "patch",
        [],
        [],
    )


def test_without_a_tag_only_the_pull_request_is_compared(tmp_path: Path) -> None:
    root = library(tmp_path, None)
    change(root, "")
    result = compare(root)
    assert "release" not in result
    breaks = result["pr"]
    assert isinstance(breaks, list) and len(breaks) == 1  # parse; _helper is private
