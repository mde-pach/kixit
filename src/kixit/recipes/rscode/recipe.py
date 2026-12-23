"""The rscode recipe: the editor's settings, tools and extensions, as rscode-setup tested them."""

from kixit.core.ports import PackageIndex, ProjectFiles, Prompter
from kixit.core.recipe import Answers, Finding, Inspection, Level, NextStep, Scope, WantedSetting
from kixit.recipes.rscode import jsonc
from kixit.recipes.rscode.bundle import Bundle, Tool
from kixit.recipes.rscode.machine import Machine, Shell, System

RSCODE = "https://github.com/rokartur/rscode/releases"
MISE = {
    System.MACOS: "brew install mise",
    System.LINUX: "curl https://mise.run | sh",
    System.WINDOWS: "winget install jdx.mise",
}
MARK = "# kixit rscode"
"""On what the recipe writes in files that are the user's too, or that only it writes."""

ON_PATH, NOT_ON_PATH = "on PATH", "not on PATH"
GONE = "removed"
SIGNED_IN = "signed in"


class RSCode:
    name = "rscode"
    scope = Scope.MACHINE
    central: str | None = None

    def __init__(self, bundle: Bundle, machine: Machine, *, github: bool = True) -> None:
        self.bundle = bundle
        self.machine = machine
        self.github = github

    @property
    def tools_file(self) -> str:
        """A file of its own in mise's configuration: the user's own list stays theirs."""
        return str(self.machine.mise_config / "conf.d" / "kixit.toml")

    def owns(self, text: str) -> bool:
        return MARK in text

    def inspect(self, files: ProjectFiles, index: PackageIndex | None) -> Inspection:
        m = self.machine
        findings = [Finding("setup", self.bundle.version, "the latest tested settings and extensions")]
        if m.editor is None:
            findings.append(Finding("rscode", "not found", f"install it first: {RSCODE}", Level.BLOCK))
        elif m.editor.version != self.bundle.rscode:
            tested = f"the setup was tested with {self.bundle.rscode}"
            findings.append(Finding("rscode", m.editor.version, tested, Level.NOTE))
        else:
            findings.append(Finding("rscode", m.editor.version))
        if m.mise is None:
            findings.append(Finding("mise", "not found", f"install it first: {MISE[m.system]}", Level.BLOCK))
        else:
            findings.append(Finding("mise", "installed"))
        findings.append(self._settings_finding(files.read(m.settings)))
        if m.system is not System.WINDOWS and m.shell is None:
            how = f"add {m.shims} to your PATH yourself"
            findings.append(Finding("shell", "not one kixit knows", how, Level.WARN))
        startups = [files.read(str(p)) or "" for p in (m.shell.startup, *m.shell.also)] if m.shell else [""]
        activated = any("mise activate" in text or str(m.shims) in text for text in startups)
        facts = {"settings": files.read(m.settings), "startup": startups[0], "activated": activated}
        return Inspection(tuple(findings), facts)

    def _settings_finding(self, text: str | None) -> Finding:
        if text is None:
            return Finding("settings", "none yet")
        try:
            jsonc.loads(text)
        except ValueError as error:
            return Finding("settings", "unreadable", f"{self.machine.settings}: {error}", Level.BLOCK)
        if jsonc.has_comments(text):
            return Finding("settings", "yours, with comments", "comments are lost if it changes", Level.WARN)
        return Finding("settings", "yours", "keys the setup doesn't manage stay")

    def previous_answers(self, files: ProjectFiles) -> Answers | None:
        return Answers() if files.read(self.tools_file) is not None else None

    def ask(self, inspection: Inspection, previous: Answers, prompter: Prompter, customise: bool) -> Answers:
        return Answers()  # the setup is applied as it was tested

    def render(
        self,
        inspection: Inspection,
        answers: Answers,
        pin: str,
        version: str,
        branch: str,
        slug: str | None,
    ) -> dict[str, str | None]:
        m, old = self.machine, inspection.facts["settings"]
        files: dict[str, str | None] = {
            m.settings: jsonc.merge(
                old if isinstance(old, str) else None, self.user_settings(), self.bundle.removed_settings
            ),
            self.tools_file: f"{MARK}: written again by `uvx kixit rscode`\n{self.bundle.tools_text}",
        }
        for path, text in self.bundle.home.items():
            files[str(m.tool_config / path)] = text
        if m.shell is not None and m.mise is not None and not inspection.facts["activated"]:
            startup = str(inspection.facts["startup"] or "")
            before = startup if not startup or startup.endswith("\n") else startup + "\n"
            files[str(m.shell.startup)] = before + startup_line(m.shell, m.mise) + "\n"
        return files

    def user_settings(self) -> dict[str, object]:
        """The setup's settings on this machine: its own paths, without what it has no tool for."""
        paths = {"${tombi}": self.machine.shim("tombi")}
        if self.machine.editor is not None:
            paths["${bun}"] = str(self.machine.editor.bun)
        left_out = self.bundle.left_out.get(self.machine.system, ())
        return {
            key: paths.get(value, value) if isinstance(value, str) else value
            for key, value in self.bundle.settings.items()
            if key not in left_out
        }

    def tools(self) -> tuple[Tool, ...]:
        return tuple(t for t in self.bundle.tools if not t.systems or self.machine.system in t.systems)

    def settings(self, inspection: Inspection) -> list[WantedSetting]:
        """In the order they are applied: GitHub's sign-in needs the tools, disabling needs the extensions."""
        wanted = [WantedSetting(f"tool:{t.name}", t.name, t.version) for t in self.tools()]
        if self.machine.system is System.WINDOWS:
            wanted.append(WantedSetting("path", "mise's tools", ON_PATH))
        wanted += [
            WantedSetting(f"extension:{name}", name, version)
            for name, version in self.bundle.extensions.items()
        ]
        wanted += [WantedSetting(f"own:{name}", name, own.version) for name, own in self.bundle.own.items()]
        wanted += [WantedSetting(f"retired:{name}", name, GONE) for name in self.bundle.retired]
        off = f"{len(self.bundle.off)} off"
        wanted.append(WantedSetting("off", "extensions off until a project needs them", off))
        if self.github:
            wanted.append(WantedSetting("github", "GitHub, for the extensions", SIGNED_IN))
        return wanted

    def next_steps(self, inspection: Inspection, answers: Answers, repo_slug: str | None) -> list[NextStep]:
        return [NextStep("Next", ("Open a new terminal, then start rscode: both find the tools.",))]


def startup_line(shell: Shell, mise: str) -> str:
    """What puts mise's tools on the PATH of the shell and of rscode, which asks a login shell for it."""
    if shell.name == "fish":
        return f"{mise} activate fish --shims | source  {MARK}"
    return f'eval "$({mise} activate {shell.name} --shims)"  {MARK}'
