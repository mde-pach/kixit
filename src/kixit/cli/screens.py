"""Everything kixit shows. Pure renderables: they take values and return rich objects."""

from rich.console import Group, RenderableType
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from kixit.core.plan import FileChange, Kind, Plan, SettingChange
from kixit.core.recipe import Finding, Inspection, Level, NextStep, Scope

SYMBOL = {
    Level.OK: ("✓", "green"),
    Level.NOTE: ("•", "cyan"),
    Level.WARN: ("!", "yellow"),
    Level.BLOCK: ("✗", "red"),
}
FOUND_IN = {Scope.PROJECT: "Project", Scope.MACHINE: "This machine"}
KIND = {Kind.CREATE: "green", Kind.UPDATE: "yellow", Kind.REMOVE: "red", Kind.UNCHANGED: "dim"}


def header(version: str, recipe: str | None, repo: str | None, branch: str | None) -> Text:
    text = Text.assemble((" kixit", "bold"), (f" {version}", "dim"))
    if recipe:
        text.append(f"  {recipe}", style="magenta")
    if repo:
        text.append("  ·  ", style="dim")
        text.append(repo)
        if branch:
            text.append(f" · {branch}", style="dim")
    return text


def findings(inspection: Inspection, scope: Scope) -> RenderableType:
    table = Table.grid(padding=(0, 2))
    table.add_column(width=1)
    table.add_column(style="bold")
    table.add_column()
    for f in inspection.findings:
        table.add_row(*_finding_row(f))
    return Group(Text(f" {FOUND_IN[scope]}", style="bold"), Panel(table, border_style="dim", padding=(0, 1)))


def _finding_row(f: Finding) -> tuple[Text, str, Text]:
    symbol, colour = SYMBOL[f.level]
    value = Text(f.value)
    if f.detail:
        value.append(f"  {f.detail}", style="dim" if f.level is not Level.BLOCK else "red")
    return Text(symbol, style=colour), f.label, value


def plan_table(plan: Plan) -> RenderableType:
    table = Table.grid(padding=(0, 2))
    for change in plan.file_changes:
        added, removed = change.counts()
        numbers = Text()
        if added:
            numbers.append(f"+{added}", style="green")
        if removed:
            numbers.append(f" -{removed}", style="red")
        table.add_row(
            Text(change.kind.value, style=KIND[change.kind]),
            change.path,
            numbers,
            Text(change.reason, style="dim"),
        )
    if not plan.file_changes:
        table.add_row(Text("files up to date", style="dim"))
    return Group(
        Text(f" Plan · {plan.recipe}", style="bold"), Panel(table, border_style="dim", padding=(0, 1))
    )


def diff(change: FileChange, position: int, total: int) -> RenderableType:
    body = (
        "\n".join(change.diff_lines()[2:]) if change.kind is Kind.UPDATE else (change.new or change.old or "")
    )
    lexer = "diff" if change.kind is Kind.UPDATE else "yaml"
    title = Text.assemble((change.kind.value, KIND[change.kind]), "  ", (change.path, "bold"))
    if change.kind is Kind.REMOVE:
        title.append("  this file will be deleted", style="red")
    if change.reason:
        title.append(f"  · {change.reason}", style="dim")
    return Panel(
        Syntax(body, lexer, theme="ansi_dark", line_numbers=change.kind is not Kind.UPDATE, word_wrap=False),
        title=title,
        title_align="left",
        subtitle=Text(f"{position} of {total}", style="dim"),
        subtitle_align="right",
        border_style=KIND[change.kind],
    )


def settings_table(changes: tuple[SettingChange, ...], title: str, where: str) -> RenderableType:
    table = Table(box=None, padding=(0, 2), header_style="dim")
    table.add_column("setting")
    table.add_column("now")
    table.add_column("wanted")
    for s in changes:
        table.add_row(s.label, Text(s.current, style="red"), Text(s.wanted, style="green"))
    heading = Text.assemble((f" {title}", "bold"), (f" · {where}", "dim"))
    return Group(heading, Panel(table, border_style="dim", padding=(0, 1)))


def next_step(step: NextStep) -> Panel:
    return Panel(
        "\n".join(step.lines), title=step.title, title_align="left", border_style="yellow", padding=(0, 2)
    )


def done(message: str) -> Text:
    return Text.assemble((" ✓ ", "green"), message)


def problem(message: str) -> Text:
    return Text.assemble((" ✗ ", "red"), message)
