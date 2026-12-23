"""The rscode recipe, on a small setup and a machine that is a folder."""

import contextlib
import dataclasses
import hashlib
import json
import sys
import weakref
import zipfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import httpx2
import pytest
from fakes import ScriptedPrompter

from kixit.adapters import machine as machine_adapter
from kixit.adapters import programs as programs_adapter
from kixit.adapters.machine import MachineFiles
from kixit.adapters.rscode import MachineSettings, read_disabled, reason, write_disabled
from kixit.app import setup
from kixit.cli.main import execute
from kixit.core.ports import SettingsError, SettingsStop
from kixit.core.recipe import Answers, RecipeError
from kixit.recipes.rscode import bundle as bundles
from kixit.recipes.rscode import jsonc
from kixit.recipes.rscode.bundle import Bundle
from kixit.recipes.rscode.machine import Editor, Machine, Shell, System
from kixit.recipes.rscode.recipe import RSCode

TOOLS = """[tools]
gh = "2.1"
"github:a/fmt" = { version = "1.0", os = ["linux", "macos"] }
"""
SETTINGS = """{
  // what formats TOML
  "tombi.path": "${tombi}",
  "sqltools.useNodeRuntime": "${bun}",
  "[dockerfile]": { "editor.formatOnSave": true },
}"""


@pytest.fixture
def bundle(tmp_path: Path) -> Bundle:
    folder = tmp_path / "bundle"
    (folder / "home" / "ruff").mkdir(parents=True)
    with zipfile.ZipFile(folder / "early.vsix", "w") as vsix:
        vsix.writestr("extension/dist/extension.js", "code")
    about = {
        "version": "3",
        "rscode": "1.2.0.1",
        "removedSettings": ["old.key"],
        "leftOutSettings": {"windows": ["[dockerfile]"]},
        "own": {"me.early": {"version": "0.1", "file": "early.vsix"}},
    }
    extensions = {
        "global": {"Some.Lint": "1.0"},
        "perFolder": {"some.astro": "2.0"},
        "disabled": ["some.envs"],
        "retired": ["some.gone"],
    }
    for name, text in {
        "bundle.json": json.dumps(about),
        "extensions.json": json.dumps(extensions),
        "settings.jsonc": SETTINGS,
        "tools.toml": TOOLS,
        "home/ruff/ruff.toml": "line-length = 100\n",
    }.items():
        (folder / name).write_text(text, encoding="utf-8")
    return bundles.load(folder)


def make_machine(home: Path, system: System = System.LINUX, shell: bool = True) -> Machine:
    return Machine(
        system=system,
        data=home / "data",
        extensions=home / "extensions",
        mise_config=home / "mise",
        shims=home / "shims",
        tool_config=home / "config",
        editor=Editor("1.2.0.1", home / "rscode", home / "cli.js", home / "bun"),
        mise="mise",
        shell=Shell("zsh", home / ".zshrc", (home / ".zprofile",)) if shell else None,
    )


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    return folder


class Programs(MachineSettings):
    """The settings, on stand-ins for mise, rscode and gh that remember what they installed."""

    def __init__(self, machine: Machine, bundle: Bundle, running: bool = False) -> None:
        super().__init__(machine, bundle, interactive=False)
        self.open = running
        self.tools = {"gh": ["1.9"]}
        self.extensions = {"some.lint": "0.9", "some.gone": "1.0"}
        self.scopes: str | None = None
        self.did: list[str] = []

    def _running(self) -> bool:
        return self.open

    def _install(self, name: str, version: str) -> None:
        self.did.append(f"{name} {version}" if name == "rscode" else name)

    def _gh(self) -> str | None:
        return "gh"

    def _run(self, command: Sequence[str], env: Mapping[str, str] | None = None) -> str:
        args = list(command)
        if args[1] == "ls":
            return json.dumps({name: [{"version": v} for v in found] for name, found in self.tools.items()})
        if args[1] == "api":
            if self.scopes is None:
                raise SettingsError("not signed in")
            return f"HTTP/2.0 200 OK\r\nX-Oauth-Scopes: {self.scopes}\r\n\r\n{{}}"
        if args[1] == "install":
            name, _, version = args[-1].rpartition("@")
            self.tools.setdefault(name, []).append(version)
        elif "--list-extensions" in args:
            return "".join(f"{name}@{version}\n" for name, version in self.extensions.items())
        elif "--install-extension" in args:
            spec = args[args.index("--install-extension") + 1]
            if spec.endswith(".vsix"):
                self.extensions["me.early"] = "0.1"
                code = self.machine.extensions / "me.early-0.1" / "dist" / "extension.js"
                code.parent.mkdir(parents=True)
                code.write_text("code", encoding="utf-8")
            else:
                name, _, version = spec.rpartition("@")
                self.extensions[name.lower()] = version
        elif "--uninstall-extension" in args:
            del self.extensions[args[-1]]
        self.did.append(args[-1])
        return ""

    def again(self) -> "Programs":
        """The same machine, read anew."""
        other = Programs(self.machine, self.bundle)
        other.tools, other.extensions = self.tools, self.extensions
        return other


def run(bundle: Bundle, programs: Programs, *, dry_run: bool = False) -> int:
    ctx = setup.Context(MachineFiles(), None, programs, None, ScriptedPrompter(), "0.1.0")
    recipe = RSCode(bundle, programs.machine, github=False)
    return execute(recipe, ctx, interactive=False, dry_run=dry_run, yes=not dry_run, customise=False)


def test_a_machine_is_set_up_then_has_nothing_left(bundle: Bundle, home: Path) -> None:
    machine = make_machine(home)
    settings = Path(machine.settings)
    settings.parent.mkdir(parents=True)
    settings.write_text('{"mine": 1, "old.key": true, "tombi.path": "x"}', encoding="utf-8")
    (home / ".zshrc").write_text("alias a=b", encoding="utf-8")
    programs = Programs(machine, bundle)

    assert run(bundle, programs, dry_run=True) == 1
    assert (programs.did, (home / "mise").exists()) == ([], False), "a dry run changes nothing"
    assert run(bundle, programs) == 0

    assert json.loads(settings.read_text(encoding="utf-8")) == {
        "mine": 1,
        "tombi.path": str(home / "shims" / "tombi"),
        "sqltools.useNodeRuntime": str(home / "bun"),
        "[dockerfile]": {"editor.formatOnSave": True},
    }
    assert (home / "mise" / "conf.d" / "kixit.toml").read_text(encoding="utf-8").endswith(TOOLS)
    assert (home / "config" / "ruff" / "ruff.toml").is_file()
    assert json.loads(settings.with_name("settings.json.bak").read_text(encoding="utf-8"))["old.key"]
    assert (home / ".zshrc.bak").read_text(encoding="utf-8") == "alias a=b"
    line = 'eval "$(mise activate zsh --shims)"  # kixit rscode\n'
    assert (home / ".zshrc").read_text(encoding="utf-8") == f"alias a=b\n{line}"
    assert programs.tools == {"gh": ["1.9", "2.1"], "github:a/fmt": ["1.0"]}
    assert programs.extensions == {"some.lint": "1.0", "some.astro": "2.0", "me.early": "0.1"}
    state = home / "data" / "User" / "globalStorage" / "state.vscdb"
    assert read_disabled(state) == ["some.astro", "some.envs"]

    assert run(bundle, programs.again(), dry_run=True) == 0


def test_windows_leaves_out_what_has_no_build_there(bundle: Bundle, home: Path) -> None:
    recipe = RSCode(bundle, make_machine(home, System.WINDOWS, shell=False))
    assert [t.name for t in recipe.tools()] == ["gh"]
    assert "[dockerfile]" not in recipe.user_settings()
    assert str(recipe.user_settings()["tombi.path"]).endswith("tombi.exe")
    inspection = recipe.inspect(MachineFiles(), None)
    assert "path" in [s.key for s in recipe.settings(inspection)]
    assert not [f for f in inspection.findings if f.label == "shell"]


@pytest.mark.parametrize("file", [".zshrc", ".zprofile"])
def test_a_shell_that_already_starts_mise_is_left_alone(bundle: Bundle, home: Path, file: str) -> None:
    (home / file).write_text('eval "$(mise activate zsh)"\n', encoding="utf-8")
    recipe = RSCode(bundle, make_machine(home))
    answers = recipe.ask(
        inspection := recipe.inspect(MachineFiles(), None), Answers(), ScriptedPrompter(), True
    )
    assert str(home / ".zshrc") not in recipe.render(inspection, answers, "", "1", "main", None)


def test_a_bare_machine_gets_everything(bundle: Bundle, home: Path) -> None:
    machine = make_machine(home)
    machine = dataclasses.replace(
        machine,
        editor=dataclasses.replace(machine.editor, version=None),
        mise=str(home / "bin" / "mise"),
        has_mise=False,
        missing=("git",),
    )
    programs = Programs(machine, bundle)
    programs.tools, programs.extensions = {}, {}
    assert run(bundle, programs, dry_run=True) == 1
    assert programs.did == []
    assert run(bundle, programs) == 0
    assert programs.did[:3] == ["packages", f"rscode {bundle.rscode}", "mise"], "before what needs them"
    assert set(programs.tools) == {"gh", "github:a/fmt"}
    assert set(programs.extensions) == {"some.lint", "some.astro", "me.early"}
    assert str(home / "bin" / "mise") in (home / ".zshrc").read_text(encoding="utf-8")


def test_without_rscode_nothing_after_it_is_tried(
    bundle: Bundle, home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    machine = make_machine(home)
    machine = dataclasses.replace(machine, editor=dataclasses.replace(machine.editor, version=None))
    programs = Programs(machine, bundle)

    def refused(*_: str) -> None:
        raise SettingsStop("no network")

    monkeypatch.setattr(programs, "_install", refused)
    assert run(bundle, programs) == 2
    assert programs.did == []
    assert capsys.readouterr().out.count("✗") == 1


class Namespace:
    """Of githubkit's client, which it only holds weakly."""

    def __init__(self, client: "Release") -> None:
        self.repos, self.client = self, weakref.ref(client)

    def get_latest_release(self, *_: str) -> "Release":
        client = self.client()
        assert client is not None, "the client has been collected"
        return client


class Release:
    """GitHub's answers for one release with one file."""

    def __init__(self, digest: str | None) -> None:
        self.rest = Namespace(self)
        self.asset = {"name": "a.zip", "browser_download_url": "https://x.test/a.zip", "digest": digest}

    def json(self) -> dict[str, object]:
        return {"tag_name": "v1", "assets": [self.asset]}


@pytest.mark.parametrize("right", [True, False])
def test_a_download_must_have_its_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, right: bool
) -> None:
    content = b"the program"
    digest = f"sha256:{hashlib.sha256(content).hexdigest()}" if right else None
    monkeypatch.setattr(programs_adapter, "GitHub", lambda _: Release(digest))
    monkeypatch.setattr(programs_adapter, "token", lambda: None)

    @contextlib.contextmanager
    def stream(*_: object, **__: object) -> Iterator[httpx2.Response]:
        yield httpx2.Response(200, content=content, request=httpx2.Request("GET", "https://x.test"))

    monkeypatch.setattr(httpx2, "stream", stream)
    if right:
        file = programs_adapter.download("a/b", None, lambda n: n == "a.zip", tmp_path)
        assert file.read_bytes() == content
    else:
        with pytest.raises(SettingsError, match="checksum"):
            programs_adapter.download("a/b", None, lambda n: n == "a.zip", tmp_path)


@pytest.mark.parametrize("system", [System.LINUX, System.WINDOWS])
def test_a_bare_machine_is_known_as_one(home: Path, monkeypatch: pytest.MonkeyPatch, system: System) -> None:
    monkeypatch.setattr(machine_adapter, "system", lambda: system)
    monkeypatch.setattr(machine_adapter, "editor_in", lambda *_: None)
    empty = {"PATH": str(home), "PROGRAMFILES": str(home), "LOCALAPPDATA": str(home / "local")}
    found = machine_adapter.find(empty, home)
    assert (found.editor.version, found.has_mise, found.missing[0]) == (None, False, "git")
    if system is System.WINDOWS:
        assert found.editor.program == home / "local" / "Programs" / "RSCode" / "rscode.exe"
        git = home / "local" / "Programs" / "Git" / "cmd"
        assert found.path == (found.shims, home / "local" / "Programs" / "mise", git)
        git.mkdir(parents=True)
        (git / "git.exe").write_text("", encoding="utf-8")
        found = machine_adapter.find(empty, home)
        assert (found.missing, found.path[-1]) == ((), git), "there, but a terminal doesn't find it"


def test_unreadable_settings_are_not_replaced(bundle: Bundle, home: Path) -> None:
    machine = make_machine(home)
    Path(machine.settings).parent.mkdir(parents=True)
    Path(machine.settings).write_text('{"mine": ', encoding="utf-8")
    assert run(bundle, Programs(machine, bundle)) == 2
    assert Path(machine.settings).read_text(encoding="utf-8") == '{"mine": '


def test_an_open_rscode_must_be_quit_first(
    bundle: Bundle, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    programs = Programs(make_machine(home), bundle, running=True)
    run(bundle, programs)
    assert programs.did == []
    assert "Quit rscode" in capsys.readouterr().out


# what the GitHub CLI has -> what is shown, and the command that completes it
SIGN_IN = {
    None: ("not signed in", "auth login --hostname github.com --scopes repo,workflow,read:user,user:email"),
    "gist, repo, workflow": (
        "without read:user, user:email",
        "auth refresh --hostname github.com --scopes read:user,user:email",
    ),
    "repo, user": ("without workflow", "auth refresh --hostname github.com --scopes workflow"),
    "repo, workflow, user": ("signed in", None),
}


@pytest.mark.parametrize("scopes", SIGN_IN)
def test_github_asks_only_for_what_is_missing(bundle: Bundle, home: Path, scopes: str | None) -> None:
    shown, command = SIGN_IN[scopes]
    programs = Programs(make_machine(home), bundle)
    programs.scopes = scopes
    assert programs.read("github") == shown
    if command is None:
        programs._sign_in()
    else:
        with pytest.raises(SettingsError, match=f"run gh {command}$"):
            programs._sign_in()


def test_our_extension_built_again_is_installed_again(bundle: Bundle, home: Path) -> None:
    programs = Programs(make_machine(home), bundle)
    programs.extensions["me.early"] = "0.1"
    assert programs.read("own:me.early") == "0.1, another build"


def test_a_folder_that_is_no_setup_is_refused(tmp_path: Path) -> None:
    with pytest.raises(RecipeError, match="doesn't hold a setup"):
        bundles.load(tmp_path)


def test_the_disabled_list_keeps_the_users_own(tmp_path: Path) -> None:
    state = tmp_path / "User" / "state.vscdb"
    assert read_disabled(state) == []
    write_disabled(state, ["mine"])
    write_disabled(state, [*read_disabled(state), "ours"])
    assert read_disabled(state) == ["mine", "ours"]


def test_settings_with_comments_are_read() -> None:
    text = '{\n  "a": "// kept", /* gone */ "b": [1, 2, /* x */ ], // gone\n}'
    assert jsonc.loads(text) == {"a": "// kept", "b": [1, 2]}
    assert jsonc.has_comments(text)
    assert not jsonc.has_comments('{"url": "https://a"}')
    assert jsonc.merge(text, {"b": [1, 2]}, ["c"]) == text, "nothing to change: written as it was"


# Where the shell's line goes, by system and shell.
STARTUP = {
    ("darwin", "zsh"): ".zshrc",
    ("darwin", "bash"): ".bash_profile",
    ("linux", "bash"): ".bashrc",
    ("linux", "fish"): ".config/fish/conf.d/kixit.fish",
}


@pytest.mark.parametrize(("platform", "shell"), STARTUP)
def test_the_machine_is_found_from_its_environment(
    home: Path, monkeypatch: pytest.MonkeyPatch, platform: str, shell: str
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    app = home / "app" / ("Resources" if platform == "darwin" else "resources") / "app"
    program = home / "app" / "MacOS" / "rscode" if platform == "darwin" else home / "app" / "rscode"
    for file, text in ((app / "product.json", '{"version": "1.2.0", "release": 5}'), (program, "")):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    mise = home / ".local" / "bin" / "mise"
    mise.parent.mkdir(parents=True)
    mise.write_text("", encoding="utf-8")
    env = {"SHELL": f"/bin/{shell}", "RSCODE_ROOT": str(home / "app"), "PATH": str(home)}
    found = machine_adapter.find(env, home)
    assert found.shell is not None
    assert found.shell.startup == home / STARTUP[platform, shell]
    assert found.editor is not None
    assert (found.editor.version, found.mise) == ("1.2.0.5", str(mise))
    assert found.shims == home / ".local" / "share" / "mise" / "shims"


def test_a_failed_tool_says_why() -> None:
    said = "mise ERROR Failed to install poetry\nmise ERROR Version: 1\nmise ERROR Run with --verbose"
    assert reason(said) == "Failed to install poetry"
    assert reason("a\nb\nc\nd\n") == "b c d"
