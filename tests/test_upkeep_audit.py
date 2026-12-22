"""The weekly upkeep's dependency fixes, from what `uv audit --output-format json` reports."""

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).parents[1] / ".github/actions/upkeep/audit.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("audit", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audit = load()


def vulnerability(name: str, version: str, ident: str, *fixes: str) -> dict[str, object]:
    # the shape uv 0.14 writes (schema "preview")
    return {
        "dependency": {"name": name, "version": version},
        "id": f"GHSA-{ident}",
        "display_id": f"PYSEC-{ident}",
        "aliases": [],
        "summary": "",
        "fix_versions": list(fixes),
    }


def given(
    tmp_path: Path,
    pyproject: str,
    *found: dict[str, object],
    statuses: tuple[object, ...] | list[object] = (),
) -> Path:
    report = {"summary": {}, "vulnerabilities": list(found), "adverse_statuses": list(statuses)}
    (tmp_path / "audit.json").write_text(json.dumps(report), encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    return tmp_path


def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, list[str], str]:
    monkeypatch.chdir(tmp_path)
    audit.main("audit.json", "pyproject.toml")
    return (
        (tmp_path / "pyproject.toml").read_text(encoding="utf-8"),
        (tmp_path / "upgrades.txt").read_text(encoding="utf-8").splitlines(),
        (tmp_path / "audit.md").read_text(encoding="utf-8"),
    )


PYPROJECT = """\
[project]
name = "demo"
keywords = ["requests"]
dependencies = [
    "requests>=2.20,<3",  # the HTTP client
    'idna',
    "jinja2>=3.1",
]

[project.optional-dependencies]
socks = ["requests[socks]>=2.0; python_version >= '3.10'"]

[dependency-groups]
dev = ["urllib3==1.26.20"]
"""


def test_each_package_moves_to_the_first_version_fixing_all_its_advisories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given(
        tmp_path,
        PYPROJECT,
        vulnerability("requests", "2.25.0", "1", "2.31.0"),
        vulnerability("requests", "2.25.0", "2", "2.32.4", "2.33.0"),
        vulnerability("idna", "2.10", "3", "3.7"),
    )
    _, upgrades, _ = run(tmp_path, monkeypatch)
    assert upgrades == ["-P", "idna>=3.7", "-P", "requests>=2.32.4"]


def test_requirements_allowing_the_vulnerable_version_are_raised_in_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given(
        tmp_path,
        PYPROJECT,
        vulnerability("requests", "2.25.0", "1", "2.32.4"),
        vulnerability("idna", "2.10", "3", "3.7"),
        vulnerability("Jinja2", "3.0.3", "4", "3.1.6"),  # its requirement already excludes 3.0.3
    )
    text, _, body = run(tmp_path, monkeypatch)
    assert text == PYPROJECT.replace('"requests>=2.20,<3"', '"requests<3,>=2.32.4"').replace(
        "'idna'", "'idna>=3.7'"
    ).replace(
        "\"requests[socks]>=2.0; python_version >= '3.10'\"",
        "\"requests[socks]>=2.32.4; python_version >= '3.10'\"",
    )
    assert 'keywords = ["requests"]' in text  # not a requirement
    assert "`idna` → `idna>=3.7`" in body


def test_a_fix_its_own_bounds_exclude_needs_a_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given(tmp_path, PYPROJECT, vulnerability("urllib3", "1.26.20", "5", "2.6.3"))
    text, upgrades, body = run(tmp_path, monkeypatch)
    # == pins replace their lower bound: the pin moves to the fix
    assert '"urllib3>=2.6.3"' in text
    assert upgrades == ["-P", "urllib3>=2.6.3"]
    given(tmp_path, PYPROJECT.replace("<3", "<2.30"), vulnerability("requests", "2.25.0", "1", "2.32.4"))
    text, _, body = run(tmp_path, monkeypatch)
    assert '"requests>=2.20,<2.30"' in text
    assert "**Needs your call**" in body and "`requests>=2.20,<2.30`" in body


def test_what_cant_be_fixed_is_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    status = {"dependency": {"name": "oldlib", "version": "1.0"}, "status": "archived"}
    given(tmp_path, PYPROJECT, vulnerability("idna", "2.10", "9"), statuses=[status])
    text, upgrades, body = run(tmp_path, monkeypatch)
    assert text == PYPROJECT and upgrades == []
    assert "**No fixed version yet**:\n  - idna 2.10 (PYSEC-9)" in body
    assert "oldlib: archived" in body


def test_nothing_found_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given(tmp_path, PYPROJECT)
    assert run(tmp_path, monkeypatch) == (PYPROJECT, [], "")


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")
def test_uv_lock_takes_the_upgrades(tmp_path: Path) -> None:
    # the lock is moved by `uv lock` with the written arguments, past the old pin, offline from the cache
    project = tmp_path / "lib"
    project.mkdir()
    (project / "pyproject.toml").write_text(
        '[project]\nname = "lib"\nversion = "0"\nrequires-python = ">=3.10"\ndependencies = ["packaging"]\n',
        encoding="utf-8",
    )
    lock = ["uv", "lock", "-q", "--directory", str(project)]
    subprocess.run([*lock, "-P", "packaging==24.0"], check=True)
    assert 'version = "24.0"' in (project / "uv.lock").read_text(encoding="utf-8")
    subprocess.run([*lock, "-P", "packaging>=24.1"], check=True)
    assert 'version = "24.0"' not in (project / "uv.lock").read_text(encoding="utf-8")
