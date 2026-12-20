"""Demo only: fails on macOS to show the report's red cells."""

import sys


def test_width_on_this_platform() -> None:
    width = 79 if sys.platform == "darwin" else 70
    assert width <= 72
