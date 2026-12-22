"""The version from git tags: in pyproject.toml, in a build, and in the local dev install."""

import os
import subprocess
import tomllib
from pathlib import Path

import pytest
from fakes import MemoryFiles
from test_setup import DEFAULTS, run

from kixit.recipes.python_lib.versioning import from_tags, supported

UV_BUILD = """\
[project]
name = "my-lib"
version = "0.3.0"  # bumped by hand
requires-python = ">=3.12"

[build-system]
requires = ["uv_build>=0.8,<0.14"]
build-backend = "uv_build"

# ours
[tool.ruff]
line-length = 100
"""


def test_a_uv_build_project_moves_to_hatchling_with_tags() -> None:
    text = from_tags(UV_BUILD)
    data = tomllib.loads(text)
    assert "version" not in data["project"] and data["project"]["dynamic"] == ["version"]
    hatchling = {"requires": ["hatchling", "hatch-vcs"], "build-backend": "hatchling.build"}
    assert data["build-system"] == hatchling
    assert data["tool"]["hatch"]["version"] == {"source": "vcs", "fallback-version": "0.0.0"}
    assert data["tool"]["uv"]["cache-keys"] == [
        {"file": "pyproject.toml"},
        {"git": {"commit": True, "tags": True}},
    ]
    assert "\n# ours\n[tool.ruff]\nline-length = 100\n" in text  # the rest as it was
    assert from_tags(text) == text


def test_uv_builds_layout_becomes_hatchlings() -> None:
    text = UV_BUILD + '\n[tool.uv.build-backend]\nmodule-name = "mylib"\nmodule-root = ""\n'
    data = tomllib.loads(from_tags(text))
    assert "build-backend" not in data["tool"]["uv"]
    assert data["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == ["mylib"]


def test_a_hatchling_project_keeps_its_requirements_and_dynamic_fields() -> None:
    text = (
        '[project]\nname = "x"\nversion = "1.0"\ndynamic = ["readme"]\n\n'
        '[build-system]\nrequires = ["hatchling>=1.27"]\nbuild-backend = "hatchling.build"\n\n'
        "[tool.uv]\npackage = true\n"
    )
    data = tomllib.loads(from_tags(text))
    assert data["project"]["dynamic"] == ["readme", "version"]
    assert data["build-system"]["requires"] == ["hatchling>=1.27", "hatch-vcs"]
    assert data["tool"]["uv"]["package"] is True and "cache-keys" in data["tool"]["uv"]


def test_its_own_choices_are_kept() -> None:
    text = (
        '[project]\nname = "x"\ndynamic = ["version"]\n\n'
        '[build-system]\nrequires = ["hatchling", "hatch-vcs>=0.4"]\nbuild-backend = "hatchling.build"\n\n'
        '[tool.hatch.version]\nsource = "vcs"\nraw-options = {local_scheme = "no-local-version"}\n\n'
        "[tool.uv]\ncache-keys = [{git = true}]\n"
    )
    assert from_tags(text) == text


@pytest.mark.parametrize("backend", ["setuptools.build_meta", "flit_core.buildapi", "pdm.backend"])
def test_other_backends_keep_their_static_version(backend: str) -> None:
    text = f'[project]\nname = "x"\nversion = "1.0"\n\n[build-system]\nbuild-backend = "{backend}"\n'
    assert not supported(text)
    assert from_tags(text) == text


def git(root: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t"}
    env["GIT_COMMITTER_EMAIL"] = "t@t"
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env=env)


@pytest.fixture
def library(tmp_path: Path) -> Path:
    root = tmp_path / "my-lib"
    (root / "src/my_lib").mkdir(parents=True)
    (root / "src/my_lib/__init__.py").write_text("", encoding="utf-8")
    (root / "pyproject.toml").write_text(from_tags(UV_BUILD), encoding="utf-8")
    (root / ".gitignore").write_text(".venv/\ndist/\n", encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "first")
    return root


def built(root: Path) -> str:
    subprocess.run(["uv", "build", "-q", "--wheel", "-o", "dist"], cwd=root, check=True, capture_output=True)
    (wheel,) = (root / "dist").glob("*.whl")
    wheel.unlink()
    return wheel.name.split("-")[1]


def installed(root: Path) -> str:
    done = subprocess.run(
        ["uv", "run", "-q", "python", "-c", "import importlib.metadata as m; print(m.version('my-lib'))"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return done.stdout.strip()


def test_a_tag_builds_its_version_and_commits_after_it_a_dev_version(library: Path) -> None:
    git(library, "tag", "v1.2.0")
    assert built(library) == "1.2.0"
    git(library, "commit", "-q", "--allow-empty", "-m", "next")
    assert built(library).startswith("1.2.1.dev1+g")


def test_the_local_install_follows_commits_and_tags(library: Path) -> None:
    # no command in between: uv run rebuilds the project when the commit or the tags change
    assert installed(library).startswith("0.0.1.dev1+g")  # no tag yet
    git(library, "tag", "v0.4.0")
    assert installed(library) == "0.4.0"
    git(library, "commit", "-q", "--allow-empty", "-m", "next")
    assert installed(library).startswith("0.4.1.dev1+g")


@pytest.mark.parametrize("backend", ["uv_build", "hatchling.build"])
def test_the_lock_stays_valid(tmp_path: Path, backend: str) -> None:
    # uv lock --locked, as CI runs it, passes on the files kixit writes
    requires = "uv_build>=0.8,<0.15" if backend == "uv_build" else "hatchling"
    text = UV_BUILD.replace('requires = ["uv_build>=0.8,<0.14"]', f'requires = ["{requires}"]').replace(
        'build-backend = "uv_build"', f'build-backend = "{backend}"'
    )
    root = tmp_path / "my-lib"
    (root / "src/my_lib").mkdir(parents=True)
    (root / "src/my_lib/__init__.py").write_text("", encoding="utf-8")
    (root / "pyproject.toml").write_text(text, encoding="utf-8")
    subprocess.run(["uv", "lock", "-q"], cwd=root, check=True)
    files = MemoryFiles({"pyproject.toml": text, "uv.lock": (root / "uv.lock").read_text(encoding="utf-8")})
    run(files, *DEFAULTS)
    for path in ("pyproject.toml", "uv.lock"):
        (root / path).write_text(files.files[path], encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    subprocess.run(["uv", "lock", "--locked"], cwd=root, check=True, capture_output=True)
