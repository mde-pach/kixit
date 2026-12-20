"""Use cases: plan a recipe, then apply the plan. The CLI passes real adapters, tests pass fakes."""

from dataclasses import dataclass

from kixit.core.plan import FileChange, Kind, Plan, SettingChange
from kixit.core.ports import GitHub, PackageIndex, Pins, ProjectFiles, Prompter, Repository
from kixit.core.recipe import Answers, Inspection, Recipe


@dataclass(frozen=True)
class Context:
    files: ProjectFiles
    repo: Repository | None
    github: GitHub | None
    pins: Pins
    prompter: Prompter
    version: str
    index: PackageIndex | None = None


@dataclass(frozen=True)
class Planned:
    inspection: Inspection
    plan: Plan
    answers: Answers
    first_run: bool


def inspect(recipe: Recipe, ctx: Context) -> Inspection:
    return recipe.inspect(ctx.files, ctx.index)


def plan(recipe: Recipe, ctx: Context, inspection: Inspection, customise: bool) -> Planned:
    previous = recipe.previous_answers(ctx.files)
    first_run = previous is None
    answers = recipe.ask(inspection, previous or Answers(), ctx.prompter, customise or first_run)
    pin = ctx.pins.commit_for(ctx.version)
    branch = ctx.repo.default_branch if ctx.repo else "main"
    slug = ctx.repo.slug if ctx.repo else None
    rendered = recipe.render(inspection, answers, pin, ctx.version, branch, slug)

    removing = set(answers.choices.get("remove", ()))
    changes: list[FileChange] = []
    for path, new in rendered.items():
        old = ctx.files.read(path)
        if old is None and new is None:
            continue
        ours = old is not None and f"uses: {recipe.central}/" in old
        if new is None and not ours and path not in removing:
            continue  # only remove files this recipe wrote, or ones the user chose to remove
        if path in removing:
            reason = "you chose to remove it"
        elif first_run and old is not None and path.startswith(".github/"):
            reason = "replaces a file kixit didn't write"
        else:
            reason = ""
        changes.append(FileChange.between(path, old, new, reason))

    settings: list[SettingChange] = []
    if ctx.github is not None and ctx.repo is not None:
        for wanted in recipe.settings(inspection):
            current = ctx.github.read_setting(ctx.repo, wanted.key)
            settings.append(SettingChange(wanted.key, wanted.label, current, wanted.wanted))
    return Planned(inspection, Plan(recipe.name, tuple(changes), tuple(settings)), answers, first_run)


def apply_files(plan: Plan, files: ProjectFiles) -> None:
    for change in plan.file_changes:
        if change.kind is Kind.REMOVE:
            files.remove(change.path)
        elif change.new is not None:
            files.write(change.path, change.new)


def apply_settings(plan: Plan, github: GitHub, repo: Repository) -> list[tuple[SettingChange, str | None]]:
    """Apply each needed setting; returns each with its error message, or None when it worked."""
    results: list[tuple[SettingChange, str | None]] = []
    for setting in plan.setting_changes:
        try:
            github.apply_setting(repo, setting.key)
        except Exception as error:  # one failed setting must not hide the others
            results.append((setting, str(error)))
        else:
            results.append((setting, None))
    return results
