from collections.abc import Sequence

import questionary

from kixit.core.ports import Choice

STYLE = questionary.Style(
    [
        ("qmark", "fg:#58a6ff bold"),
        ("question", "bold"),
        ("pointer", "fg:#58a6ff bold"),
        ("highlighted", "fg:#58a6ff bold"),
        ("selected", "fg:#3fb950"),
        ("answer", "fg:#3fb950 bold"),
        ("instruction", "fg:#7d8590"),
    ]
)


class Cancelled(Exception):
    pass


def _ask(question: questionary.Question) -> object:
    answer = question.ask()
    if answer is None:  # Ctrl-C
        raise Cancelled
    return answer


class Interactive:
    def confirm(self, message: str, default: bool) -> bool:
        return bool(_ask(questionary.confirm(message, default=default, style=STYLE)))

    def select(self, message: str, choices: Sequence[Choice], default: str) -> str:
        options = [questionary.Choice(c.label, value=c.value) for c in choices]
        return str(_ask(questionary.select(message, choices=options, default=default, style=STYLE)))

    def checkbox(self, message: str, choices: Sequence[Choice]) -> list[str]:
        options = [questionary.Choice(c.label, value=c.value, checked=c.checked) for c in choices]
        answer = _ask(questionary.checkbox(message, choices=options, style=STYLE))
        return [str(v) for v in answer] if isinstance(answer, list) else []

    def text(self, message: str, default: str) -> str:
        return str(_ask(questionary.text(message, default=default, style=STYLE)))


class Defaults:
    """For --yes and scripts: every question takes its default, nothing is asked."""

    def confirm(self, message: str, default: bool) -> bool:
        return default

    def select(self, message: str, choices: Sequence[Choice], default: str) -> str:
        return default

    def checkbox(self, message: str, choices: Sequence[Choice]) -> list[str]:
        return [c.value for c in choices if c.checked]

    def text(self, message: str, default: str) -> str:
        return default
