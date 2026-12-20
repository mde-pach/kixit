"""Badges under the README's title: CI, the Pythons and systems the CI tests, the license.

They are written from the classifiers each time the recipe runs, so they follow the matrix. kixit
finds them again by their label and URL, without any marker in the README.
"""

import re
from urllib.parse import quote

SHIELDS = "https://img.shields.io"
OS_LABEL = {"linux": "linux", "macos": "macos", "windows": "windows"}
_OURS = re.compile(
    r"\[!\[CI\]\(https://github\.com/[^)\s]+/actions/workflows/ci\.yml/badge\.svg\)\]\([^)\s]+\)"
    # a hand-written shield with one of these labels is replaced too, so it isn't shown twice
    rf"|!\[(?:Python|OS|License)\]\({re.escape(SHIELDS)}/[^)\s]+\)"
)


def _static(label: str, message: str) -> str:
    def part(text: str) -> str:
        return quote(text.replace("-", "--").replace("_", "__"), safe="")

    return f"![{label}]({SHIELDS}/badge/{part(label.lower())}-{part(message)}-blue)"


def badges(slug: str | None, pythons: list[str], oses: list[str]) -> list[str]:
    found = []
    if slug:
        workflow = f"https://github.com/{slug}/actions/workflows/ci.yml"
        found.append(f"[![CI]({workflow}/badge.svg)]({workflow})")
    if pythons:
        span = pythons[0] if len(pythons) == 1 else f"{pythons[0]} to {pythons[-1]}"
        found.append(_static("Python", span))
    if oses:
        found.append(_static("OS", " | ".join(OS_LABEL[o] for o in oses)))
    if slug:
        found.append(f"![License]({SHIELDS}/github/license/{slug})")
    return found


def apply(readme: str, wanted: list[str]) -> str:
    """The README with kixit's badges replaced by `wanted`: where they were, else under the title."""
    kept: list[str] = []
    at: int | None = None
    for line in readme.splitlines(keepends=True):
        rest = _OURS.sub("", line)
        if rest == line:
            kept.append(line)
            continue
        if at is None:
            at = len(kept)
        if rest.strip():
            kept.append(rest.strip() + "\n")
    block = [f"{badge}\n" for badge in wanted]
    if at is not None:
        return "".join([*kept[:at], *block, *kept[at:]])
    if not block:
        return readme
    title = next((i for i, line in enumerate(kept) if line.startswith("# ")), None)
    if title is None:
        return "".join([*block, "\n", *kept])
    after = kept[title + 1 : title + 2]
    gap = ["\n"] if after and after[0].strip() else []
    return "".join([*kept[: title + 1], "\n", *block, *gap, *kept[title + 1 :]])
