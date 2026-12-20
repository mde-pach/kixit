import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

PYPROJECT = """\
[project]
name = "demo"
version = "1.0.0"
requires-python = ">=3.12"
classifiers = [
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
{os_lines}]

[build-system]
requires = ["uv_build>=0.8"]
build-backend = "uv_build"
"""


def pyproject(*os_classifiers: str) -> str:
    return PYPROJECT.format(os_lines="".join(f'    "{c}",\n' for c in os_classifiers))
