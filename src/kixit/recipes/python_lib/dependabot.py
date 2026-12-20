"""A project's own dependabot.yml: kixit owns its github-actions entry for the root folder, nothing else.

The project's other entries (pip, docker, another folder...) and settings (registries...) are kept
after kixit's, as YAML: their values stay, their comments don't (the diff shows it).
"""

from typing import Any

import yaml


def _ours(entry: object) -> bool:
    if not isinstance(entry, dict) or entry.get("package-ecosystem") != "github-actions":
        return False
    folders = entry.get("directories") or [entry.get("directory")]
    return isinstance(folders, list) and any(f in ("/", "") for f in folders)


def kept(existing: str | None) -> str:
    """The project's part of an existing dependabot.yml, to append to kixit's; empty when there is none."""
    if existing is None:
        return ""
    try:
        config = yaml.safe_load(existing)
    except yaml.YAMLError:
        return ""
    if not isinstance(config, dict):
        return ""
    entries = [e for e in config.get("updates") or [] if not _ours(e)]
    others: dict[str, Any] = {k: v for k, v in config.items() if k not in ("version", "updates")}
    text = ""
    if entries:
        dumped = yaml.safe_dump(entries, sort_keys=False, default_flow_style=False)
        text += "".join(f"  {line}" if line.strip() else line for line in dumped.splitlines(keepends=True))
    if others:
        text += yaml.safe_dump(others, sort_keys=False, default_flow_style=False)
    return text
