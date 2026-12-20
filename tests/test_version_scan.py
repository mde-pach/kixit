"""The weekly scan in python-versions-scan.yml, run on uv's own download listing."""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

SCAN = Path(__file__).parents[1] / ".github/workflows/python-versions-scan.yml"


def scan_script() -> str:
    """The Python the workflow runs, as written in it."""
    lines = SCAN.read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "python3 - <<'EOF'")
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "EOF")
    return textwrap.dedent("\n".join(lines[start + 1 : end]))


def build(version: str, variant: str | None) -> dict[str, object]:
    major, minor, patch = (int(p) for p in version.split("."))
    entry: dict[str, object] = {
        "implementation": "cpython",
        "version": version,
        "version_parts": {"major": major, "minor": minor, "patch": patch},
    }
    if variant is not None:
        entry["variant"] = variant
    return entry


# uv up to 0.8 left `variant` out for the normal build; newer uv says "default"
@pytest.mark.parametrize("normal", [None, "default"])
def test_a_newer_stable_cpython_is_found(tmp_path: Path, normal: str | None) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nclassifiers = ["Programming Language :: Python :: 3.14"]\n'
    )
    available = [build("3.14.11", normal), build("3.15.3", normal), build("3.15.3", "freethreaded")]
    (tmp_path / "available.json").write_text(json.dumps(available))
    output = tmp_path / "output"
    subprocess.run(
        [sys.executable, "-c", scan_script()],
        cwd=tmp_path,
        env={"GITHUB_OUTPUT": str(output)},
        check=True,
        capture_output=True,
    )
    assert output.read_text().splitlines() == ['newer=["3.15"]', "highest=3.15"]
