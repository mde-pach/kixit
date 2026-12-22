"""What a library changed in the workflow files kixit writes, kept when kixit writes them again.

kixit's parts are the jobs of its templates. In an existing file it keeps, line for line:
- the jobs that are the library's own (they call no central workflow): before the report, when
  the file has one, and in its `needs` when they were listed there;
- a part replaced by the library: a job with a part's name that calls no central workflow (parts that
  call one only: jobs with steps, like the PyPI upload, stay kixit's; and `earlier`, the jobs kixit
  itself wrote with steps before they became parts);
- on a part: an `if:` (a part switched off) when the template sets none, and the `with:` values the
  template doesn't set (except `dropped`, the answers kixit asks for itself), when they still make
  sense: every `needs.<job>` they read is a job the part waits for. Earlier kixit lines read jobs
  that are gone.
Jobs that call a central workflow without being a part are earlier kixit parts: they go.
It reads block-style YAML, the way kixit writes it.
"""

import re
from dataclasses import dataclass, field

import yaml

JOB = re.compile(r"^  ([A-Za-z0-9_-]+):\s*(?:#.*)?$")
KEY = re.compile(r"^    ([A-Za-z0-9_-]+):(.*)$")
WITH = re.compile(r"^      ([A-Za-z0-9_-]+):")
NEEDS = re.compile(r"^    needs: \[(.*)\]\s*$")
READS = re.compile(r"\bneeds\.([A-Za-z0-9_-]+)")


@dataclass
class Job:
    name: str
    lines: list[str] = field(default_factory=list)  # comments above it, its key line, its body

    def calls(self, central: str) -> bool:
        return any(line.strip().startswith(f"uses: {central}/") for line in self.lines)

    def key(self, name: str) -> list[str]:
        """The lines of one of the job's keys (`if`, `with`…): its line and the deeper ones under it."""
        start = next(
            (i for i, line in enumerate(self.lines) if (m := KEY.match(line)) and m[1] == name), None
        )
        if start is None:
            return []
        end = start + 1
        while (
            end < len(self.lines)
            and (not self.lines[end].strip() or _indent(self.lines[end]) > 4)
            and not JOB.match(self.lines[end])
        ):
            end += 1
        while end > start + 1 and not self.lines[end - 1].strip():
            end -= 1
        return self.lines[start:end]


def split(text: str) -> tuple[list[str], list[Job]]:
    """The lines up to `jobs:`, and each job with the comments right above it."""
    lines = text.splitlines()
    at = next((i for i, line in enumerate(lines) if re.match(r"^jobs:\s*(?:#.*)?$", line)), None)
    if at is None:
        return lines, []
    jobs: list[Job] = []
    pending: list[str] = []
    for line in lines[at + 1 :]:
        if match := JOB.match(line):
            jobs.append(Job(match[1], [*pending, line]))
            pending = []
        elif not line.strip() or line.startswith("  #"):  # a comment at job level introduces the next job
            pending.append(line)
        elif jobs:
            jobs[-1].lines += [*pending, line]
            pending = []
    if jobs:
        jobs[-1].lines += pending
    return lines[: at + 1], jobs


def merge(
    template: str,
    existing: str | None,
    central: str,
    dropped: dict[str, tuple[str, ...]],
    earlier: frozenset[str] = frozenset(),
) -> str:
    """The template, with what `existing` (the file kixit wrote before, edited) changed kept."""
    head, parts = split(template)
    _, before = split(existing or "")
    if not parts:
        return template
    names = {p.name for p in parts}
    calling = {p.name for p in parts if p.calls(central)}
    old = {j.name: j for j in before}
    own = [j for j in before if j.name not in names and not j.calls(central)]
    jobs: list[Job] = []
    for part in parts:
        mine = old.get(part.name)
        if mine is not None and part.name in calling and not mine.calls(central) and part.name not in earlier:
            jobs.append(mine)  # replaced by the library
        elif mine is not None and mine.calls(central):
            jobs.append(_keep(part, mine, dropped.get(part.name, ())))
        else:
            jobs.append(part)
    report = next((j for j in jobs if j.name == "report" and j.calls(central)), None)
    if report is not None:
        listed = _needs(old["report"]) if "report" in old else []
        _add_needs(report, [j.name for j in own if j.name in listed])
        at = jobs.index(report)
        jobs[at:at] = own
    else:
        jobs += own
    body = [line for job in jobs for line in _spaced(job.lines)]
    return "\n".join([*head, *body]).rstrip("\n") + "\n"


def _keep(part: Job, mine: Job, dropped: tuple[str, ...]) -> Job:
    kept = Job(part.name, list(part.lines))
    waits = set(_needs(part))
    switch = mine.key("if")
    if switch and not part.key("if") and _reads_only(switch, waits):
        at = next(i for i, line in enumerate(kept.lines) if JOB.match(line)) + 1
        kept.lines[at:at] = switch
    theirs = _with(mine)
    ours = {k for k, _ in _with(part)}
    extra = [
        lines for key, lines in theirs if key not in ours and key not in dropped and _reads_only(lines, waits)
    ]
    if extra:
        block = part.key("with")
        if block:
            at = kept.lines.index(block[-1]) + 1
            kept.lines[at:at] = [line for lines in extra for line in lines]
        else:
            at = _last(kept)
            kept.lines[at:at] = ["    with:", *(line for lines in extra for line in lines)]
    return kept


def _with(job: Job) -> list[tuple[str, list[str]]]:
    """The `with:` values of a job, each with its lines, in block style."""
    block = job.key("with")
    if not block:
        return []
    inline = block[0].split(":", 1)[1].strip()
    if inline and not inline.startswith("#"):
        loaded = yaml.safe_load(inline)
        if not isinstance(loaded, dict):
            return []
        return [(str(k), [f"      {k}: {_scalar(v)}"]) for k, v in loaded.items()]
    values: list[tuple[str, list[str]]] = []
    for line in block[1:]:
        if match := WITH.match(line):
            values.append((match[1], [line]))
        elif values and (_indent(line) > 6 or not line.strip()):
            values[-1][1].append(line)
    return values


def _scalar(value: object) -> str:
    dumped: str = yaml.safe_dump(value, default_flow_style=True, width=10_000).strip()
    return dumped.removesuffix("...").strip()


def _needs(job: Job) -> list[str]:
    """The jobs a job waits for, written `needs: [a, b]` or `needs: a`."""
    block = job.key("needs")
    if not block:
        return []
    value = block[0].split(":", 1)[1].split("#")[0].strip()
    return [n.strip() for n in value.strip("[]").split(",") if n.strip()]


def _reads_only(lines: list[str], waits: set[str]) -> bool:
    """Lines whose `needs.<job>` expressions all read jobs in `waits`."""
    return all(name in waits for line in lines for name in READS.findall(line))


def _add_needs(job: Job, names: list[str]) -> None:
    for i, line in enumerate(job.lines):
        if match := NEEDS.match(line):
            listed = [n.strip() for n in match[1].split(",") if n.strip()]
            job.lines[i] = f"    needs: [{', '.join([*listed, *(n for n in names if n not in listed)])}]"
            return


def _last(job: Job) -> int:
    """Where to add a key to a job: after its last line that isn't blank."""
    end = len(job.lines)
    while end > 0 and not job.lines[end - 1].strip():
        end -= 1
    return end


def _spaced(lines: list[str]) -> list[str]:
    """A job's lines, with exactly one blank line between jobs."""
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return [*lines[start:end], ""]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))
