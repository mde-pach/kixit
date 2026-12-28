"""Render the CI report as Markdown from the files the run's jobs left in $REPORT_DIR.

Layout of $REPORT_DIR (python-report.yml fills it):
  run.json, jobs.jsonl       the run and its jobs, from the GitHub API
  data/report-lint/          ruff.json, format.json (ruff --output-format=json), ty.json (gitlab)
  data/report-tests-<py>-<os>/  junit.xml, and coverage.json on one cell
  data/report-section-*/     *.md written by the project's own jobs, added as they are
  dist/                      the built distributions
  base/summary.json          what the last green run on the base branch saved
  changes.diff               `git diff --unified=0` of this change
It writes the Markdown to stdout and this run's summary.json to $REPORT_DIR.

The comment on a pull request reads, in this order: how to try the pull request, its docs, then the
verdict and the cards. `report.py start` writes it as the run starts (docs being built, checks
running); `report.py docs` says whether the pull request's docs need building.
"""

import json
import os
import re
import sys
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

Level = Literal["green", "orange", "red"]
DOT: dict[Level, str] = {"green": "🟢", "orange": "🟠", "red": "🔴"}
SYSTEMS = {"linux": "Linux", "macos": "macOS", "windows": "Windows"}
ROWS = 20
CELL_JOB = re.compile(r"tests \((3\.\d+t?), (linux|macos|windows)\)$")
CELL_DIR = re.compile(r"report-tests-(3\.\d+t?)-(linux|macos|windows)$")
# the Zensical plugins that write pages from the code
CODE_PLUGINS = {"mkdocstrings", "api-autonav", "mkdocs-autoapi"}
OPS = ("==", "!=", "<=", ">=", "<", ">", "not in", "in", "is not", "is")
WHERE = re.compile(r"^(.+?\.py):(\d+): ")
HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")


@dataclass
class Cell:
    python: str
    system: str
    ok: bool
    url: str
    reported: bool = False
    ran: bool = True  # False: GitHub gave the job no runner (cancelled before it started)

    @property
    def label(self) -> str:
        return f"{self.python} {SYSTEMS[self.system]}"


@dataclass
class Failure:
    name: str
    path: str
    line: int
    message: str
    cells: list[Cell] = field(default_factory=list)


@dataclass
class Rule:
    tool: str
    code: str
    url: str
    count: int
    path: str
    line: int


@dataclass
class Tests:
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    failures: list[Failure] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.passed + self.failed + self.skipped


@dataclass
class Coverage:
    percent: float
    limit: float | None
    new_lines: int
    new_covered: int
    uncovered: list[tuple[str, int, int]]


@dataclass
class Vulnerable:
    name: str
    version: str
    fix: str  # the first version fixing every advisory ('' when none does yet)
    ids: list[str]


@dataclass
class Deprecation:
    category: str
    message: str
    where: str  # path:line, in the repository when it's there
    count: int


@dataclass
class Report:
    repo: str
    sha: str
    run: dict[str, Any]
    pull_request: bool
    base_branch: str
    cells: list[Cell]
    lint_url: str
    linters: list[str]
    rules: list[Rule]
    tests: Tests
    coverage: Coverage | None
    build_ok: bool | None
    build_url: str
    dist: list[tuple[str, int]]
    failed_jobs: list[tuple[str, str]]
    sections: list[str]
    base: dict[str, Any] | None
    seconds: int
    head_repo: str = ""
    preview_url: str = ""
    docs: str = ""  # build, unchanged, or empty without docs
    docs_failed: str = ""  # the link to the docs job, when it failed
    api: dict[str, Any] | None = None  # api.py's comparison of the public API
    vulnerable: list[Vulnerable] = field(default_factory=list)
    unmaintained: list[str] = field(default_factory=list)  # archived or quarantined projects
    deprecations: list[Deprecation] = field(default_factory=list)
    wheel_bytes: int | None = None  # the build's wheel
    import_us: int | None = None  # its top-level packages' import, in a fresh interpreter

    @property
    def lint(self) -> int:
        return sum(r.count for r in self.rules)

    def summary(self) -> dict[str, Any]:
        return {
            "sha": self.sha,
            "tests": self.tests.total,
            "coverage": self.coverage.percent if self.coverage else None,
            "lint": self.lint,
            "seconds": self.seconds,
            "wheel_bytes": self.wheel_bytes,
            "import_us": self.import_us,
        }


# reading


def read_jobs(directory: Path) -> list[dict[str, Any]]:
    path = directory / "jobs.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def relative(path: str) -> str:
    workspace = os.environ.get("GITHUB_WORKSPACE", os.getcwd())
    return (os.path.relpath(path, workspace) if os.path.isabs(path) else path).replace("\\", "/")


PYRIGHTS = {
    "pyright": "https://microsoft.github.io/pyright/#/configuration?id=type-check-diagnostics-settings",
    "basedpyright": "https://docs.basedpyright.com/latest/configuration/config-files/#diagnostic-settings-defaults",
}
# mypy documents its optional checks on a second page
MYPY_OPTIONAL = {
    "type-arg",
    "no-untyped-def",
    "redundant-cast",
    "redundant-self",
    "comparison-overlap",
    "no-untyped-call",
    "no-any-return",
    "no-any-unimported",
    "unreachable",
    "deprecated",
    "redundant-expr",
    "possibly-undefined",
    "truthy-bool",
    "truthy-iterable",
    "ignore-without-code",
    "unused-awaitable",
    "unused-ignore",
    "explicit-override",
    "mutable-override",
    "unimported-reveal",
    "explicit-any",
    "exhaustive-match",
    "untyped-decorator",
}
BLACK = "https://black.readthedocs.io/en/stable/the_black_code_style/current_style.html"


# the result file each tool of the lint job leaves, in the order the card lists them
LINTERS = {
    "ruff": "ruff.json",
    "ruff format": "format.json",
    "black": "black.txt",
    "ty": "ty.json",
    "mypy": "mypy.json",
    "pyright": "pyright.json",
    "basedpyright": "basedpyright.json",
}


FORMATTERS = ("ruff format", "black")


def read_linters(lint: Path) -> list[str]:
    """The tools that ran: the project picks its formatter and type checker."""
    return [tool for tool, name in LINTERS.items() if (lint / name).exists()]


def read_rules(lint: Path) -> list[Rule]:
    rules: dict[tuple[str, str], Rule] = {}

    def add(tool: str, code: str, url: str, path: str, line: int) -> None:
        rule = rules.setdefault((tool, code), Rule(tool, code, url, 0, path, line))
        rule.count += 1

    for name in ("ruff.json", "format.json"):
        if (lint / name).exists():
            for d in json.loads((lint / name).read_text(encoding="utf-8") or "[]"):
                code = d.get("code") or "syntax-error"
                url = d.get("url") or "https://docs.astral.sh/ruff/formatter/"
                add(
                    "ruff format" if code == "unformatted" else "ruff",
                    code,
                    url,
                    relative(d["filename"]),
                    d["location"]["row"],
                )
    if (lint / "ty.json").exists():
        for d in json.loads((lint / "ty.json").read_text(encoding="utf-8") or "[]"):
            code = d["check_name"]
            url = f"https://docs.astral.sh/ty/reference/rules/#{code}"
            add("ty", code, url, d["location"]["path"], d["location"]["positions"]["begin"]["line"])
    if (lint / "mypy.json").exists():  # one JSON object per line
        for line in (lint / "mypy.json").read_text(encoding="utf-8").splitlines():
            if line.startswith("{"):
                d = json.loads(line)
                code = d.get("code") or "error"
                page = "error_code_list2" if code in MYPY_OPTIONAL else "error_code_list"
                url = f"https://mypy.readthedocs.io/en/stable/{page}.html#code-{code}"
                add("mypy", code, url, relative(d["file"]), d["line"])
    for tool, docs in PYRIGHTS.items():
        if (lint / f"{tool}.json").exists():
            text = (lint / f"{tool}.json").read_text(encoding="utf-8")
            for d in json.loads(text or "{}").get("generalDiagnostics", []):
                if d["severity"] == "error":
                    code = d.get("rule") or "error"
                    add(tool, code, docs, relative(d["file"]), d["range"]["start"]["line"] + 1)
    if (lint / "black.txt").exists():
        for line in (lint / "black.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("would reformat "):
                add("black", "unformatted", BLACK, relative(line.removeprefix("would reformat ")), 1)
    return sorted(rules.values(), key=lambda r: (-r.count, r.code))


def split_assert(message: str) -> tuple[str, str] | None:
    """`assert got <op> expected` → (expected, got); None when the message isn't a plain comparison."""
    first = message.splitlines()[0].removeprefix("AssertionError: ") if message else ""
    if not first.startswith("assert "):
        return None
    body = first.removeprefix("assert ")
    for op in OPS:
        if f" {op} " in body:
            got, expected = body.split(f" {op} ", 1)
            return (expected if op == "==" else f"{op} {expected}"), got
    return None


def read_tests(data: Path, cells: dict[tuple[str, str], Cell]) -> Tests:
    status: dict[str, str] = {}
    failures: dict[str, Failure] = {}
    for directory in sorted(data.glob("report-tests-*")):
        match = CELL_DIR.match(directory.name)
        results = sorted(directory.glob("junit*.xml"))  # the tests, and the docs' examples
        if not match or not results:
            continue
        cell = cells.setdefault((match[1], match[2]), Cell(match[1], match[2], True, ""))
        cell.reported = True
        for case in (c for result in results for c in ET.parse(result).iter("testcase")):
            key = f"{case.get('classname', '')}::{case.get('name', '')}"
            problem = case.find("failure")
            if problem is None:
                problem = case.find("error")
            if problem is not None:
                status[key] = "failed"
                if key not in failures:
                    where = [
                        WHERE.match(line.replace("\\", "/")) for line in (problem.text or "").splitlines()
                    ]
                    found = next((m for m in reversed(where) if m), None)
                    failures[key] = Failure(
                        case.get("name", ""),
                        found[1] if found else "",
                        int(found[2]) if found else 0,
                        problem.get("message", "") or (problem.text or "").strip(),
                    )
                failures[key].cells.append(cell)
            elif case.find("skipped") is not None:
                status.setdefault(key, "skipped")
            elif status.get(key) != "failed":
                status[key] = "passed"
    values = list(status.values())
    return Tests(
        values.count("passed"), values.count("failed"), values.count("skipped"), list(failures.values())
    )


def added_lines(diff: str) -> dict[str, set[int]]:
    lines: dict[str, set[int]] = {}
    current: set[int] | None = None
    for text in diff.splitlines():
        if text.startswith("+++ "):
            current = lines.setdefault(text[6:], set()) if text.startswith("+++ b/") else None
        elif current is not None and (match := HUNK.match(text)):
            start, count = int(match[1]), int(match[2] if match[2] is not None else 1)
            current.update(range(start, start + count))
    return lines


def ranges(numbers: list[int]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for n in sorted(numbers):
        if spans and n == spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], n)
        else:
            spans.append((n, n))
    return spans


def in_repo(measured: str, root: Path) -> str:
    """A measured file's path in the repository: the tests run on the installed wheel, so coverage
    sees the library in site-packages (src/pkg/x.py or pkg/x.py in the repository)."""
    path = measured.replace("\\", "/")
    _, found, inside = path.partition("site-packages/")
    if not found:
        return path
    for candidate in (inside, f"src/{inside}"):
        if (root / candidate).is_file():
            return candidate
    elsewhere = sorted(p for p in root.glob(f"**/{inside}") if not {".venv", "site-packages"} & set(p.parts))
    return elsewhere[0].relative_to(root).as_posix() if elsewhere else path


def read_coverage(data: Path, diff: str, pyproject: Path) -> Coverage | None:
    found = sorted(data.glob("report-tests-*/coverage.json"))
    if not found:
        return None
    report = json.loads(found[0].read_text(encoding="utf-8"))
    limit = None
    if pyproject.exists():
        settings = (
            tomllib.loads(pyproject.read_text(encoding="utf-8"))
            .get("tool", {})
            .get("coverage", {})
            .get("report", {})
        )
        limit = settings.get("fail_under")
    new = covered = 0
    uncovered: list[tuple[str, int, int]] = []
    changed = added_lines(diff)
    for measured, info in report["files"].items():
        path = in_repo(measured, pyproject.parent)
        executed, missing = set(info["executed_lines"]), set(info["missing_lines"])
        added = changed.get(path, set())
        new += len(added & (executed | missing))
        covered += len(added & executed)
        uncovered += [(path, a, b) for a, b in ranges(sorted(added & missing))]
    return Coverage(round(report["totals"]["percent_covered"], 1), limit, new, covered, uncovered)


WARNINGS = ("DeprecationWarning", "PendingDeprecationWarning", "FutureWarning")


def read_deprecations(data: Path, root: Path) -> list[Deprecation]:
    """The deprecation warnings the tests raised (pytest-reportlog's log), the same one counted once."""
    found: dict[tuple[str, str, str], Deprecation] = {}
    for log in sorted(data.glob("report-tests-*/pytest-log.jsonl")):
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("$report_type") != "WarningMessage" or entry.get("category") not in WARNINGS:
                continue
            where = _where(str(entry.get("filename", "")), root) + (
                f":{entry['lineno']}" if entry.get("lineno") else ""
            )
            key = (entry["category"], str(entry.get("message", "")), where)
            if key in found:
                found[key].count += 1
            else:
                found[key] = Deprecation(entry["category"], str(entry.get("message", "")), where, 1)
    return sorted(found.values(), key=lambda d: (-d.count, d.where))


def _where(filename: str, root: Path) -> str:
    """A warning's file: in the repository when it's there, else from site-packages on."""
    path = filename.replace("\\", "/")
    try:
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        pass
    mapped = in_repo(path, root)
    if mapped != path:
        return mapped
    _, inside, rest = path.partition("site-packages/")
    return f"site-packages/{rest}" if inside else path


def read_audit(path: Path) -> tuple[list[Vulnerable], list[str]]:
    """uv audit's findings: each vulnerable package with its first full fix, and unmaintained ones."""
    if not path.exists():
        return [], []
    try:
        audit = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError:
        return [], []
    packages: dict[str, Vulnerable] = {}
    unfixed: set[str] = set()
    for item in audit.get("vulnerabilities") or []:
        dependency = item.get("dependency", {})
        name, version = str(dependency.get("name", "")), str(dependency.get("version", ""))
        found = packages.setdefault(name, Vulnerable(name, version, "", []))
        found.ids.append(str(item.get("display_id") or item.get("id", "")))
        fixes = sorted(_release(f) for f in item.get("fix_versions") or [] if _release(f) > _release(version))
        if not fixes:
            unfixed.add(name)
        elif not found.fix or fixes[0] > _release(found.fix):
            found.fix = ".".join(map(str, fixes[0]))
    for name in unfixed:
        packages[name].fix = ""
    statuses = audit.get("adverse_statuses") or []
    unmaintained = [
        str((s.get("dependency") or {}).get("name") or s.get("name") or s) if isinstance(s, dict) else str(s)
        for s in statuses
    ]
    return sorted(packages.values(), key=lambda v: v.name.lower()), unmaintained


def _release(version: str) -> tuple[int, ...]:
    """A version's release numbers, enough to order fixes (report.py runs without packaging)."""
    numbers = re.findall(r"\d+", version.split("+")[0])
    return tuple(int(n) for n in numbers[:4]) or (0,)


def part_outputs(needs: str, part: str) -> dict[str, Any]:
    """The outputs of one job the report waits for, from the caller's toJSON(needs)."""
    try:
        loaded = json.loads(needs) if needs else {}
    except json.JSONDecodeError:
        return {}
    job = loaded.get(part) if isinstance(loaded, dict) else None
    outputs = job.get("outputs") if isinstance(job, dict) else None
    return outputs if isinstance(outputs, dict) else {}


def read(directory: Path) -> Report:
    env = os.environ
    repo = f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{env.get('GITHUB_REPOSITORY', '')}"
    run = (
        json.loads((directory / "run.json").read_text(encoding="utf-8"))
        if (directory / "run.json").exists()
        else {}
    )
    cells: dict[tuple[str, str], Cell] = {}
    lint_url = build_url = ""
    build_ok: bool | None = None
    failed: list[tuple[str, str]] = []
    for job in read_jobs(directory):
        name, url, ok = job["name"], job.get("html_url", ""), job.get("conclusion") in ("success", "skipped")
        if match := CELL_JOB.search(name):
            # a job GitHub never gave a runner ends cancelled with an empty runner_name
            ran = not (
                "runner_name" in job and not job["runner_name"] and job.get("conclusion") == "cancelled"
            )
            cells[(match[1], match[2])] = Cell(match[1], match[2], ok, url, ran=ran)
        elif name.endswith("lint"):
            lint_url = url
            if not ok:
                failed.append(("lint", url))
        elif name.endswith("/ build") or name == "build":
            build_url, build_ok = url, ok
        elif not ok and job.get("conclusion") and not name.endswith("report"):
            failed.append((name, url))
    data = directory / "data"
    tests = read_tests(data, cells)
    docs_part = part_outputs(env.get("NEEDS", ""), "docs")
    diff = (
        (directory / "changes.diff").read_text(encoding="utf-8")
        if (directory / "changes.diff").exists()
        else ""
    )
    vulnerable, unmaintained = read_audit(directory / "audit.json")
    build_file = data / "report-build" / "build.json"
    build: dict[str, Any] = json.loads(build_file.read_text(encoding="utf-8")) if build_file.exists() else {}
    base_file = directory / "base" / "summary.json"
    started = run.get("run_started_at")
    seconds = int((datetime.now(UTC) - datetime.fromisoformat(started)).total_seconds()) if started else 0
    return Report(
        repo=repo,
        sha=env.get("HEAD_SHA") or env.get("GITHUB_SHA", ""),
        run=run,
        pull_request=env.get("GITHUB_EVENT_NAME") == "pull_request",
        base_branch=env.get("BASE_BRANCH", ""),
        cells=sorted(
            cells.values(),
            key=lambda c: (int(c.python.split(".")[1].rstrip("t")), list(SYSTEMS).index(c.system)),
        ),
        lint_url=lint_url,
        linters=read_linters(data / "report-lint"),
        rules=read_rules(data / "report-lint"),
        tests=tests,
        coverage=read_coverage(data, diff, Path("pyproject.toml")),
        build_ok=build_ok,
        build_url=build_url,
        dist=sorted((p.name, p.stat().st_size) for p in (directory / "dist").glob("*") if p.is_file()),
        failed_jobs=failed,
        sections=[p.read_text(encoding="utf-8").strip() for p in sorted(data.glob("report-section-*/*.md"))],
        base=json.loads(base_file.read_text(encoding="utf-8")) if base_file.exists() else None,
        seconds=seconds,
        head_repo=env.get("HEAD_REPO", ""),
        preview_url=str(docs_part.get("url") or env.get("PREVIEW_URL", "")),
        docs=str(docs_part.get("state") or env.get("DOCS", "")),
        docs_failed=next((u for n, u in failed if n.startswith("docs /")), ""),
        api=json.loads((directory / "api.json").read_text(encoding="utf-8"))
        if (directory / "api.json").exists()
        else None,
        vulnerable=vulnerable,
        unmaintained=unmaintained,
        deprecations=read_deprecations(data, Path.cwd()),
        wheel_bytes=build.get("wheel_bytes"),
        import_us=build.get("import_us"),
    )


# writing


def code(text: str) -> str:
    text = text.replace("|", "\\|").replace("\n", " ")
    return f"`` {text} ``" if "`" in text else f"`{text}`"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def chip(level: Level, text: str) -> str:
    return f"<kbd>{DOT[level]} {text}</kbd>"


def sign(n: float) -> str:
    n = round(n, 1)
    shown = int(n) if n == int(n) else n
    return f"+{shown}" if n > 0 else f"\u2212{-shown}" if n < 0 else "±0"


def duration(seconds: int) -> str:
    return f"{seconds // 60}m {seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


def quote(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines())


def dropdown(title: str, body: str) -> str:
    return f"<details><summary>{title}</summary>\n\n{body}\n\n</details>"


def link(r: Report, path: str, a: int, b: int = 0, *, lines_only: bool = False) -> str:
    span = f"#L{a}-L{b}" if b and b != a else f"#L{a}" if a else ""
    lines = f"{a}" + (f"\u2013{b}" if b and b != a else "")
    shown = (lines if lines_only else f"{path}:{lines}") if a else path
    return f"[{code(shown)}]({r.repo}/blob/{r.sha}/{path}{span})"


def more(rows: int) -> str:
    return f"\n\n<sub>and {rows - ROWS} more</sub>" if rows > ROWS else ""


def delta(r: Report, key: str, now: float | None) -> str:
    if r.base is None or now is None or r.base.get(key) is None:
        return ""
    return f" ({sign(now - r.base[key])})"


def coverage_level(c: Coverage, r: Report) -> Level:
    if c.limit is not None and c.percent < c.limit:
        return "red"
    if r.base and r.base.get("coverage") is not None and c.percent < r.base["coverage"]:
        return "orange"
    return "green"


def red_cells(r: Report) -> list[Cell]:
    return [c for c in r.cells if not c.ok and c.ran]


def unrun_cells(r: Report) -> list[Cell]:
    return [c for c in r.cells if not c.ran]


def cell_level(c: Cell) -> Level:
    return "green" if c.ok else "red" if c.ran else "orange"


def verdict(r: Report) -> str:
    problems = [name for name, _ in r.failed_jobs]
    if r.rules and "lint" not in problems:
        problems.insert(0, "lint")
    if red := red_cells(r):
        problems.append(f"{len(red)} of {len(r.cells)} test cells")
    if r.build_ok is False:
        problems.append("build")
    unrun = unrun_cells(r)
    if not problems and not unrun:
        return "✅ Ready to merge" if r.pull_request else "✅ All checks passed"
    head = "Not ready to merge" if r.pull_request else "Checks failed" if problems else "Checks incomplete"
    said = [f"{' and '.join(problems)} failed"] if problems else []
    if unrun:
        names = ", ".join(c.label for c in unrun)
        said.append(f"{names} didn't run (GitHub had no runner for {'them' if len(unrun) > 1 else 'it'})")
    return f"❌ {head}: {'; '.join(said)}"


def header(r: Report) -> str:
    run_url = r.run.get("html_url", "")
    title = f"{r.run.get('name', 'ci')} #{r.run.get('run_number', '')}".strip()
    against = (
        f" compared with {r.base_branch} [{code(r.base['sha'][:7])}]({r.repo}/commit/{r.base['sha']})"
        if r.base
        else f" · nothing on {r.base_branch} to compare with yet"
        if r.base_branch
        else ""
    )
    commit = f"[{code(r.sha[:7])}]({r.repo}/commit/{r.sha})"
    line = f"<sub>{title} · {commit}{against} · [workflow run]({run_url})</sub>"
    chips = [
        chip(
            "red" if r.tests.failed or red_cells(r) else "green",
            f"{r.tests.total} tests{delta(r, 'tests', r.tests.total)}",
        )
    ]
    if r.coverage:
        level = coverage_level(r.coverage, r)
        chips.append(
            chip(level, f"coverage {r.coverage.percent} %{delta(r, 'coverage', r.coverage.percent)}")
        )
    chips.append(chip("red" if r.rules else "green", f"{r.lint} lint{delta(r, 'lint', r.lint)}"))
    slower = r.base is not None and r.base.get("seconds") and r.seconds > 1.2 * r.base["seconds"]
    shift = f" ({sign(r.seconds - r.base['seconds'])}s)" if r.base and r.base.get("seconds") else ""
    chips.append(chip("orange" if slower else "green", f"{duration(r.seconds)}{shift}"))
    chips += size_chips(r)
    pythons: dict[str, list[Cell]] = {}
    for cell in r.cells:
        pythons.setdefault(cell.python, []).append(cell)
    rows = [
        f"<kbd>🐍 {py}</kbd> "
        + " ".join(
            f"[{chip(cell_level(c), SYSTEMS[c.system])}]({c.url})"
            if c.url
            else chip(cell_level(c), SYSTEMS[c.system])
            for c in cells
        )
        for py, cells in pythons.items()
    ]
    return f"## {verdict(r)}\n{line}\n\n{' '.join(chips)}\n\n" + "\\\n".join(rows)


def lint_card(r: Report) -> str:
    tools = dict.fromkeys(r.linters, 0)
    for rule in r.rules:
        tools[rule.tool] = tools.get(rule.tool, 0) + rule.count
    new = (
        f", {sign(r.lint - r.base['lint'])} compared with {r.base_branch}"
        if r.base and r.base.get("lint") is not None
        else ""
    )
    bullets = []
    for tool, count in tools.items():
        codes = ", ".join(
            f"{code(x.code)} \u00d7{x.count}" for x in r.rules if x.tool == tool and tool not in FORMATTERS
        )
        what = (
            plural(count, "file") + " to reformat"
            if tool in FORMATTERS
            else plural(count, "issue") + (f": {codes}" if codes else "")
        )
        bullets.append(f"- **{tool}** {what if count else 'clean'}")
    table = "| Rule | Count | First at |\n|---|--:|---|\n" + "\n".join(
        f"| [{code(x.code)}]({x.url}) <sub>{x.tool}</sub> | {x.count} | {link(r, x.path, x.line)} |"
        for x in r.rules[:ROWS]
    )
    inline = (
        "\n\n<sub>The first 10 of each tool are also shown inline on the Files tab</sub>"
        if r.pull_request
        else ""
    )
    title = (
        f"#### [Lint]({r.lint_url}) · {plural(r.lint, 'issue')}{new}"
        if r.lint_url
        else f"#### Lint · {plural(r.lint, 'issue')}{new}"
    )
    return quote(
        f"[!CAUTION]\n{title}\n"
        + "\n".join(bullets)
        + "\n\n"
        + dropdown("Issues by rule", table + more(len(r.rules)) + inline)
    )


def failure_row(r: Report, f: Failure) -> str:
    parsed = split_assert(f.message)
    expected, got = parsed if parsed else ("", f.message.splitlines()[0][:160] if f.message else "")
    name = (
        f"[{code(f.name)}]({r.repo}/blob/{r.sha}/{f.path}#L{f.line})<br><sub>{link(r, f.path, f.line)}</sub>"
        if f.path
        else code(f.name)
    )
    cells = "<br>".join(f"[{c.label}]({c.url})" if c.url else c.label for c in f.cells)
    return f"| {name} | {code(expected) if expected else '—'} | {code(got) if got else '—'} | {cells} |"


def tests_card(r: Report) -> str:
    t, red = r.tests, red_cells(r)
    compared = (
        f"\n- **{sign(t.total - r.base['tests'])}** tests compared with {r.base_branch}"
        if r.base and r.base.get("tests") is not None
        else ""
    )
    silent = [c for c in red if not c.reported]
    crashed = "".join(f"\n- [{c.label}]({c.url}) failed before pytest reported" for c in silent)
    unrun = unrun_cells(r)
    missing = "".join(
        f"\n- [{c.label}]({c.url}) didn't run: GitHub had no runner for it; re-run the job" for c in unrun
    )
    counts = f"- **{t.passed}** passed · **{t.skipped}** skipped{compared}{crashed}{missing}"
    if not t.failed and not red:
        ran = len(r.cells) - len(unrun)
        where = f"{ran} of {len(r.cells)}" if unrun else f"{len(r.cells)}"
        kind = "WARNING" if unrun else "TIP"
        return quote(f"[!{kind}]\n#### Tests · all passed on {where} cells\n{counts}")
    table = "| Test | Expected | Got | Failed on |\n|---|---|---|---|\n" + "\n".join(
        failure_row(r, f) for f in t.failures[:ROWS]
    )
    details = (
        "\n\n" + dropdown(plural(len(t.failures), "failing test"), table + more(len(t.failures)))
        if t.failures
        else ""
    )
    return quote(
        f"[!CAUTION]\n#### Tests · {t.failed} failed on {len(red)} of {len(r.cells)} cells\n{counts}{details}"
    )


def coverage_card(r: Report, c: Coverage) -> str:
    level = coverage_level(c, r)
    kind = {"green": "TIP", "orange": "WARNING", "red": "CAUTION"}[level]
    state = {
        "green": "",
        "orange": ", down but above the limit" if c.limit else ", down",
        "red": ", below the limit",
    }[level]
    bullets = []
    if r.base and r.base.get("coverage") is not None:
        bullets.append(
            f"- **{sign(c.percent - r.base['coverage'])}** compared with {r.base_branch}"
            + (f" · limit {c.limit} %" if c.limit else "")
        )
    elif c.limit:
        bullets.append(f"- limit {c.limit} %")
    if c.new_lines:
        bullets.append(f"- **{c.new_covered} of {c.new_lines}** new lines covered")
    table = "| File | Lines |\n|---|---|\n" + "\n".join(
        f"| {code(p)} | {link(r, p, a, b, lines_only=True)} |" for p, a, b in c.uncovered[:ROWS]
    )
    details = "\n\n" + dropdown("Uncovered new lines", table + more(len(c.uncovered))) if c.uncovered else ""
    return quote(f"[!{kind}]\n#### Coverage · {c.percent} %{state}\n" + "\n".join(bullets) + details)


def size_chips(r: Report) -> list[str]:
    """The wheel's size and its import time, orange when clearly up on the base branch: the wheel by a
    fifth, the import by half and 5 ms at least (a single measure moves by a few ms)."""
    chips = []
    before = r.base or {}
    if r.wheel_bytes is not None:
        was = int(before.get("wheel_bytes") or 0)
        grew = bool(was) and r.wheel_bytes > 1.2 * was
        change = r.wheel_bytes - was
        shift = f" ({'+' if change >= 0 else '\u2212'}{size(abs(change))})" if was else ""
        chips.append(chip("orange" if grew else "green", f"wheel {size(r.wheel_bytes)}{shift}"))
    if r.import_us is not None:
        was = int(before.get("import_us") or 0)
        slower = bool(was) and r.import_us > 1.5 * was and r.import_us - was > 5000
        shift = f" ({sign((r.import_us - was) / 1000)} ms)" if was else ""
        chips.append(chip("orange" if slower else "green", f"import {r.import_us / 1000:.1f} ms{shift}"))
    return chips


def size(n: int) -> str:
    return f"{n / 1024:.0f} kB" if n >= 1024 else f"{n} B"


def api_card(r: Report, api: dict[str, Any]) -> str:
    """What this pull request breaks, and what the next release has to be. Informative: never fails."""
    if api.get("error"):
        return quote(f"[!NOTE]\n#### API · couldn't be read\n- {api['error']}")
    if not api.get("packages"):
        return ""
    broken: list[dict[str, str]] = api.get("pr") or []
    release: dict[str, Any] = api.get("release") or {}
    title = f"{len(broken)} breaking change{'s' * (len(broken) != 1)}" if broken else "no breaking change"
    bullets = []
    if release.get("next"):
        since = [f"{n} breaking change{'s' * (n != 1)}" for n in [len(release.get("breaks", []))] if n] + [
            f"{n} addition{'s' * (n != 1)}" for n in [len(release.get("added", []))] if n
        ]
        bullets.append(
            f"- next release: **{release['next']}** ({release['kind']}"
            + (f": {', '.join(since)}" if since else ": no API change")
            + f" since {release['tag']})"
        )
    elif r.pull_request or broken:
        bullets.append("- next release: no v* tag yet")
    details = []
    if broken:
        rows = "\n".join(f"- {_breakage(r, b)}" for b in broken[:ROWS]) + more(len(broken))
        details.append(dropdown("Breaking changes in this pull request", rows))
    if release.get("breaks") and not r.pull_request:
        rows = "\n".join(f"- {_breakage(r, b)}" for b in release["breaks"][:ROWS]) + more(
            len(release["breaks"])
        )
        details.append(dropdown(f"Breaking changes since {release['tag']}", rows))
    if release.get("added"):
        rows = "\n".join(f"- {code(a)}" for a in release["added"][:ROWS]) + more(len(release["added"]))
        details.append(dropdown(f"Added since {release['tag']}", rows))
    kind = "WARNING" if broken else "NOTE"
    body = "\n".join(bullets) + "".join(f"\n\n{d}" for d in details)
    if not r.pull_request:
        title = f"next release {release['next']}" if release.get("next") else "no v* tag yet"
    return quote(f"[!{kind}]\n#### API · {title}\n{body}".rstrip())


DEPRECATION_ROWS = 100  # the PR comment's size is limited: the run's summary has them all


def dependencies_card(r: Report) -> str:
    """Known vulnerabilities in the lock, unmaintained projects, and the deprecations the tests met.
    Informative: the weekly upkeep fixes what it can."""
    titles, bullets, details = [], [], []
    if r.vulnerable:
        n = len(r.vulnerable)
        titles.append(f"{n} vulnerable")
        bullets += [
            f"- **{code(v.name)} {v.version}**: "
            + (f"fixed in {v.fix}" if v.fix else "no fixed version yet")
            + f" ({', '.join(v.ids)})"
            for v in r.vulnerable
        ]
    if r.unmaintained:
        titles.append(f"{len(r.unmaintained)} unmaintained")
        names = ", ".join(code(u) for u in r.unmaintained)
        bullets.append(f"- archived or quarantined on the index: {names}")
    if r.deprecations:
        n = sum(d.count for d in r.deprecations)
        titles.append(f"{n} deprecation warning{'s' * (n != 1)}")
        rows = "| Warning | Where | Times |\n|---|---|---|\n" + "\n".join(
            f"| {d.category}: {d.message.replace('|', '\\|').splitlines()[0] if d.message else ''} "
            f"| {_deprecation_where(r, d.where)} | {d.count} |"
            for d in r.deprecations[:DEPRECATION_ROWS]
        )
        extra = len(r.deprecations) - DEPRECATION_ROWS
        rows += f"\n\n{extra} more in the run's summary." if extra > 0 else ""
        details.append(dropdown(f"Deprecations ({len(r.deprecations)} different)", rows))
    kind = "WARNING" if r.vulnerable else "NOTE"
    body = "\n".join(bullets) + "".join(f"\n\n{d}" for d in details)
    return quote(f"[!{kind}]\n#### Dependencies · {', '.join(titles)}\n{body}".rstrip())


def _deprecation_where(r: Report, where: str) -> str:
    path, _, line = where.rpartition(":")
    if not line.isdigit():
        path, line = where, ""
    if path.startswith(("site-packages/", "/")) or not path:
        return code(where)
    return link(r, path, int(line)) if line else code(path)


def _breakage(r: Report, b: dict[str, str]) -> str:
    path, _, line = b.get("path", "").partition(":")
    where = link(r, path, int(line)) if path and line.isdigit() else code(path) if path else ""
    return f"{where} {b['text']}".strip()


def rest_card(r: Report) -> str:
    # a lint job that failed with nothing readable (a tool that didn't start) is listed with the failed jobs
    lint_failed = any(n == "lint" for n, _ in r.failed_jobs)
    names = [*r.linters[:-2], " and ".join(r.linters[-2:])] if r.linters else []
    shows_lint = not r.rules and not lint_failed
    lines = [f"- **Lint** {', '.join(names) + ' ' if names else ''}clean"] if shows_lint else []
    files = " · ".join(
        f"[{code(name)}]({r.run.get('html_url', '')}#artifacts) <sub>{size(n)}</sub>" for name, n in r.dist
    )
    if r.build_ok is False:
        return quote(f"[!CAUTION]\n#### [Build]({r.build_url}) failed")
    if r.build_ok is not None:
        lines.append(f"- **Build** {files}" if files else "- **Build** passed")
    if not lines:
        return ""
    title = "Lint and build" if shows_lint and r.build_ok is not None else "Lint" if shows_lint else "Build"
    return quote(f"[!TIP]\n#### {title}\n" + "\n".join(lines))


def try_card(pull_request: bool, head_repo: str, sha: str) -> str:
    """How to try this pull request: install its commit."""
    if not pull_request or not head_repo or not sha:
        return ""
    source = f"git+https://github.com/{head_repo}@{sha}"
    return "\n".join(["#### Try this pull request", f'```\npip install "{source}"\nuv add "{source}"\n```'])


def loading(loader: str, text: str, url: str) -> str:
    """The one loader of the comment, before a text linking to what is running."""
    return f'<img src="{loader}" width="14" height="14" alt=""> [{text}]({url})'


def docs_card(state: str, *, preview: str = "", failed: str = "", loader: str = "", link: str = "") -> str:
    """The pull request's docs: being built, not built (nothing changed), its preview, or the failure."""
    if state == "unchanged":
        return "#### 📖 Docs\nNo docs changes in this pull request: not built."
    if state != "build":
        return ""
    if loader:
        return "#### 📖 Docs\n" + loading(loader, "Building the docs preview…", link)
    if failed:
        return f"#### 📖 Docs\n❌ [The docs build failed]({failed})"
    if preview:
        return f"#### 📖 Docs\n[Preview of this pull request's docs]({preview})"
    return "#### 📖 Docs\nBuilt; no preview for this pull request."


def docs_changed(changed: list[str], config: str) -> bool:
    """Whether the changed files reach the docs: zensical.toml, its docs_dir, and Python files when the
    site documents the code with a plugin that reads it."""
    project = tomllib.loads(config).get("project", {})
    folder = str(project.get("docs_dir", "docs")).removeprefix("./").strip("/") + "/"
    plugins = project.get("plugins", {})  # a table, or a list of names and tables
    names = (
        plugins
        if isinstance(plugins, dict)
        else [n for p in plugins for n in ([p] if isinstance(p, str) else p)]
    )
    code = not CODE_PLUGINS.isdisjoint(names)
    return any(p == "zensical.toml" or p.startswith(folder) or (code and p.endswith(".py")) for p in changed)


def other_card(r: Report) -> str:
    others = [(n, u) for n, u in r.failed_jobs if n != "lint" or not r.rules]
    return (
        quote("[!CAUTION]\n#### Other jobs failed\n" + "\n".join(f"- [{n}]({u})" for n, u in others))
        if others
        else ""
    )


def render(r: Report) -> str:
    cards = [
        try_card(r.pull_request, r.head_repo, r.sha),
        docs_card(r.docs, preview=r.preview_url, failed=r.docs_failed) if r.pull_request else "",
        header(r),
        lint_card(r) if r.rules else "",
        other_card(r),
        tests_card(r),
        coverage_card(r, r.coverage) if r.coverage else "",
        api_card(r, r.api) if r.api else "",
        dependencies_card(r) if r.vulnerable or r.unmaintained or r.deprecations else "",
        rest_card(r),
        *r.sections,
    ]
    return "\n\n".join(c for c in cards if c) + "\n"


def render_start() -> str:
    """The comment while the run goes: how to try the pull request, its docs as they are now (DOCS:
    build, built, failed, unchanged), the checks running. Each loading line links to what it waits for."""
    env = os.environ
    run = f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{env.get('GITHUB_REPOSITORY', '')}"
    run += f"/actions/runs/{env.get('GITHUB_RUN_ID', '')}"
    loader, state, job = env.get("LOADER_URL", ""), env.get("DOCS", ""), env.get("DOCS_URL", "") or run
    docs = {
        "build": docs_card("build", loader=loader, link=job),
        "built": docs_card("build", preview=env.get("PREVIEW_URL", "")),
        "failed": docs_card("build", failed=job),
        "unchanged": docs_card("unchanged"),
    }.get(state, "")
    cards = [
        try_card(True, env.get("HEAD_REPO", ""), env.get("HEAD_SHA", "")),
        docs,
        "#### Checks\n" + loading(loader, "Checks running…", run),
    ]
    return "\n\n".join(c for c in cards if c) + "\n"


def docs_state() -> str:
    """For GITHUB_OUTPUT: build, unchanged (a pull request that changes no docs), or empty without docs."""
    env = os.environ
    if not Path("zensical.toml").is_file():
        return ""
    if env.get("GITHUB_EVENT_NAME") != "pull_request":
        return "build"
    changed = [line for line in env.get("CHANGED", "").splitlines() if line]
    return (
        "build" if docs_changed(changed, Path("zensical.toml").read_text(encoding="utf-8")) else "unchanged"
    )


def main() -> None:
    if sys.argv[1:] == ["start"]:
        sys.stdout.write(render_start())
        return
    if sys.argv[1:] == ["docs"]:
        sys.stdout.write(f"docs={docs_state()}\n")
        return
    directory = Path(os.environ.get("REPORT_DIR", ".report"))
    report = read(directory)
    (directory / "summary.json").write_text(json.dumps(report.summary()), encoding="utf-8")
    # read by the Verdict step, which fails the job: this job is the one check to require
    (directory / "verdict.txt").write_text(
        verdict(report).removeprefix("✅ ").removeprefix("❌ "), encoding="utf-8"
    )
    (directory / "passed").unlink(missing_ok=True)
    if verdict(report).startswith("✅"):
        (directory / "passed").touch()
    sys.stdout.write(render(report))


if __name__ == "__main__":
    main()
