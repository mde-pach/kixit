"""What rscode-setup publishes: the tested settings, tools and extensions, as one folder."""

import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from kixit.core.recipe import RecipeError
from kixit.recipes.rscode import jsonc


@dataclass(frozen=True)
class Tool:
    name: str
    version: str
    systems: tuple[str, ...]
    """The systems it has a build for; empty: all of them."""


@dataclass(frozen=True)
class OwnExtension:
    version: str
    file: Path


@dataclass(frozen=True)
class Bundle:
    version: str
    rscode: str
    """The rscode release the setup was tested with."""
    settings: Mapping[str, object]
    removed_settings: tuple[str, ...]
    """Keys an earlier version of the setup wrote, which it no longer does."""
    left_out: Mapping[str, tuple[str, ...]]
    """Settings that don't apply on a system."""
    tools: tuple[Tool, ...]
    tools_text: str
    home: Mapping[str, str]
    """Files of the user-level tool configuration, by their path under it."""
    extensions: Mapping[str, str]
    own: Mapping[str, OwnExtension]
    off: tuple[str, ...]
    """Extensions installed but disabled: one of ours enables them in the projects that need them."""
    retired: tuple[str, ...]
    """Extensions an earlier version of the setup installed, which it no longer does."""


def load(folder: Path) -> Bundle:
    """The bundle in this folder. Raises RecipeError when it isn't one."""
    try:
        about = json.loads(_text(folder / "bundle.json"))
        extensions = json.loads(_text(folder / "extensions.json"))
        tools_text = _text(folder / "tools.toml")
        home = folder / "home"
        return Bundle(
            version=about["version"],
            rscode=about["rscode"],
            settings=jsonc.loads(_text(folder / "settings.jsonc")),
            removed_settings=tuple(about["removedSettings"]),
            left_out={system: tuple(keys) for system, keys in about["leftOutSettings"].items()},
            tools=_tools(tools_text),
            tools_text=tools_text,
            home={p.relative_to(home).as_posix(): _text(p) for p in sorted(home.rglob("*")) if p.is_file()},
            extensions={**extensions["global"], **extensions["perFolder"]},
            own={
                name: OwnExtension(own["version"], folder / own["file"]) for name, own in about["own"].items()
            },
            off=(*extensions["perFolder"], *extensions["disabled"]),
            retired=tuple(extensions["retired"]),
        )
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise RecipeError(
            f"{folder} doesn't hold a setup this version of kixit can read: {error!r}"
        ) from error


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _tools(text: str) -> tuple[Tool, ...]:
    tools: list[Tool] = []
    for name, spec in tomllib.loads(text)["tools"].items():
        if isinstance(spec, str):
            tools.append(Tool(name, spec, ()))
        else:
            tools.append(Tool(name, spec["version"], tuple(spec.get("os", ()))))
    return tuple(tools)
