"""Settings files as VS Code reads them: JSON with comments and trailing commas."""

import json
import re
from collections.abc import Iterable, Mapping

_STRING_OR_EXTRA = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|,(?=\s*[}\]])', re.DOTALL)
_COMMENT = re.compile(r'"(?:\\.|[^"\\])*"|(//|/\*)')


def _strip(text: str) -> str:
    """Without comments, then without trailing commas (a comment may sit between a comma and its bracket)."""
    for _ in range(2):
        text = _STRING_OR_EXTRA.sub(lambda m: m[0] if m[0].startswith('"') else "", text)
    return text


def loads(text: str) -> dict[str, object]:
    stripped = _strip(text)
    data: object = json.loads(stripped) if stripped.strip() else {}
    if not isinstance(data, dict):
        raise ValueError("a settings file must hold a JSON object")
    return data


def has_comments(text: str) -> bool:
    return any(m[1] for m in _COMMENT.finditer(text))


def merge(old: str | None, ours: Mapping[str, object], removed: Iterable[str]) -> str:
    """Our keys win, keys no longer managed go, every other key of the user stays. A file that already says
    all of it is left as it is written."""
    current = loads(old or "")
    gone = set(removed)
    merged = {k: v for k, v in current.items() if k not in gone} | dict(ours)
    if old is not None and merged == current:
        return old
    return json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
