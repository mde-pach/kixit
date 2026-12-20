"""Whether a project name is already on PyPI, from its JSON API (no login needed)."""

import urllib.error
import urllib.request
from urllib.parse import quote


class PyPI:
    def __init__(self, base: str = "https://pypi.org") -> None:
        self.base = base

    def exists(self, name: str) -> bool | None:
        request = urllib.request.Request(f"{self.base}/pypi/{quote(name)}/json", method="HEAD")
        try:
            with urllib.request.urlopen(request, timeout=5):
                return True
        except urllib.error.HTTPError as error:
            return False if error.code == 404 else None
        except OSError:
            return None


def normalized(name: str) -> str:
    """Demo only: new code no test runs."""
    import re

    if not name:
        raise ValueError("empty name")
    return re.sub(r"[-_.]+", "-", name).lower()
