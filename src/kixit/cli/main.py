"""Commands. Wires the real adapters into the use cases and shows each step."""

import os
import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as dist_version
from pathlib import Path
from typing import Annotated

from cyclopts import App, Parameter
from rich.console import Console

from kixit.adapters.files import LocalFiles
from kixit.adapters.git import LocalGit
from kixit.adapters.github import GitHubApi, GitHubError
from kixit.adapters.pins import GitHubTags, PinError
from kixit.adapters.pypi import PyPI
from kixit.app import setup
from kixit.cli import screens
from kixit.cli.prompts import Cancelled, Defaults, Interactive
from kixit.core.plan import Kind, Plan
from kixit.core.ports import Choice, Pins, Prompter
from kixit.core.recipe import Recipe, RecipeError
from kixit.recipes import RECIPES

console = Console(highlight=False)
app = App(
    name="kixit",
    help="Set up a project once, then keep it set up: run a recipe, and run it again to update.",
    version=lambda: _version(),
)

DryRun = Annotated[bool, Parameter(help="Show the plan and stop. Exit code 1 if something would change.")]
Yes = Annotated[
    bool, Parameter(name=["--yes", "-y"], help="No questions: apply files and settings with the defaults.")
]
NoGitHub = Annotated[bool, Parameter(help="Write the files only; don't touch GitHub settings.")]
Customise = Annotated[bool, Parameter(help="Ask the questions again (systems, services, setup command).")]
PathOpt = Annotated[Path, Parameter(help="The project to work on.")]


def _version() -> str:
    try:
        return dist_version("kixit")
    except PackageNotFoundError:
        return "0.0.0"


class FixedPin:
    def __init__(self, sha: str) -> None:
        self.sha = sha

    def commit_for(self, version: str) -> str:
        return self.sha


@app.default
def recipes(*, path: PathOpt = Path()) -> int:
    """List the recipes. Running one again re-applies it: that is the update."""
    repo = LocalGit(path).repository()
    console.print(screens.header(_version(), None, repo.slug if repo else None, None))
    console.print("\n Set up a recipe, or run it again to update it:\n")
    for name in RECIPES:
        console.print(f"   uvx kixit {name}")
    console.print()
    return 0


def _register(recipe: Recipe) -> None:
    @app.command(name=recipe.name)
    def command(
        *,
        dry_run: DryRun = False,
        yes: Yes = False,
        no_github: NoGitHub = False,
        customise: Customise = False,
        path: PathOpt = Path(),
    ) -> int:
        return _run(recipe, path, dry_run=dry_run, yes=yes, no_github=no_github, customise=customise)

    command.__doc__ = f"Set up {recipe.name}, or update it if it's already there."


for _recipe in RECIPES.values():
    _register(_recipe)


def _run(recipe: Recipe, path: Path, *, dry_run: bool, yes: bool, no_github: bool, customise: bool) -> int:
    interactive = sys.stdin.isatty() and sys.stdout.isatty() and not yes and not dry_run
    prompter: Prompter = Interactive() if interactive else Defaults()
    repo = LocalGit(path).repository()
    github = None if no_github or repo is None else GitHubApi.from_login()
    if repo is not None and not no_github and github is None:
        console.print(
            screens.problem(
                "No GitHub login: run `gh auth login` (or set GH_TOKEN) to check the repository settings."
            )
        )
    pins: Pins = (
        FixedPin(os.environ["KIXIT_PIN"]) if os.environ.get("KIXIT_PIN") else GitHubTags(recipe.central)
    )
    ctx = setup.Context(LocalFiles(path), repo, github, pins, prompter, _version(), PyPI())

    console.print(
        screens.header(
            ctx.version, recipe.name, repo.slug if repo else None, repo.default_branch if repo else None
        )
    )
    console.print()
    inspection = setup.inspect(recipe, ctx)
    console.print(screens.findings(inspection))
    if inspection.blocked:
        console.print(screens.problem(f"{recipe.name} can't set up this project. Nothing was changed."))
        return 2

    try:
        planned = setup.plan(recipe, ctx, inspection, customise)
    except Cancelled:
        console.print(screens.problem("Cancelled. Nothing was changed."))
        return 2
    except (PinError, GitHubError, RecipeError) as error:
        console.print(screens.problem(str(error)))
        return 2
    plan = planned.plan

    console.print()
    console.print(screens.plan_table(plan))
    if plan.setting_changes and repo is not None:
        console.print(screens.settings_table(plan.setting_changes, repo.slug, None))

    if not plan.has_changes:
        console.print(screens.done(f"{recipe.name} is up to date."))
        return 0
    if dry_run:
        console.print(" Dry run: nothing written.", style="dim")
        return 1
    if not interactive and not yes:
        console.print(
            screens.problem("No terminal to ask in. Run with --yes to apply, or --dry-run to check.")
        )
        return 2

    try:
        if plan.file_changes and interactive and not _review(plan, prompter):
            console.print(screens.problem("Cancelled. Nothing was changed."))
            return 2
        setup.apply_files(plan, ctx.files)
        if plan.file_changes:
            console.print(screens.done(_files_summary(plan)))
        if plan.setting_changes and github is not None and repo is not None:
            login = github.login()
            if login is None:
                console.print(screens.problem("The GitHub token was refused: run `gh auth login` again."))
            elif prompter.confirm(f"Apply the {len(plan.setting_changes)} GitHub settings as {login}?", True):
                for setting, failure in setup.apply_settings(plan, github, repo):
                    if failure:
                        console.print(screens.problem(f"{setting.label}: {failure}"))
                    else:
                        console.print(screens.done(f"{setting.label}: {setting.wanted}"))
    except Cancelled:
        console.print(screens.problem("Cancelled."))
        return 2

    if planned.first_run:
        for step in recipe.next_steps(inspection, planned.answers, repo.slug if repo else None):
            console.print()
            console.print(screens.next_step(step))
    if plan.file_changes:
        # the default branch requires the report check, so changes reach it through a pull request
        console.print(
            "\n Then open a pull request with these changes:\n"
            '   git switch -c ci && git add -A && git commit -m "ci: kixit" && git push -u origin ci\n',
            style="dim",
        )
    return 0


def _review(plan: Plan, prompter: Prompter) -> bool:
    """Page through every diff. Applying is only offered on the last one."""
    changes = plan.file_changes
    i = 0
    while True:
        console.print(screens.diff(changes[i], i + 1, len(changes)))
        last = i == len(changes) - 1
        choices = [Choice("apply", "Apply all changes")] if last else [Choice("next", "Next file →")]
        if i > 0:
            choices.append(Choice("back", "← Previous file"))
        choices.append(Choice("cancel", "Cancel"))
        action = prompter.select("", choices, choices[0].value)
        if action == "apply":
            return True
        if action == "cancel":
            return False
        i += 1 if action == "next" else -1


def _files_summary(plan: Plan) -> str:
    kinds = [c.kind for c in plan.file_changes]
    words = {Kind.CREATE: "created", Kind.UPDATE: "updated", Kind.REMOVE: "removed"}
    return "Files: " + ", ".join(f"{kinds.count(k)} {w}" for k, w in words.items() if kinds.count(k))


def run() -> None:
    try:
        result = app()
    except KeyboardInterrupt:
        console.print(screens.problem("Cancelled."))
        result = 2
    sys.exit(result if isinstance(result, int) else 0)
