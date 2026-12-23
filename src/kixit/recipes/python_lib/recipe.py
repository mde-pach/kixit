"""python-lib: CI, release, docs and Python-version upkeep for a pure-Python library."""

import json
import tomllib
from datetime import date
from importlib import resources
from urllib.parse import urlencode

import jinja2
import yaml

from kixit.core.ports import Choice, PackageIndex, ProjectFiles, Prompter
from kixit.core.recipe import Answers, Finding, Inspection, Level, NextStep, Scope, WantedSetting
from kixit.recipes.python_lib import badges, dependabot, keep, project, tools, versioning
from kixit.recipes.python_lib import classifiers as cls

CENTRAL = "mde-pach/kixit"
WORKFLOWS = ".github/workflows"
OWNED = {
    "ci": f"{WORKFLOWS}/ci.yml",
    "release": f"{WORKFLOWS}/release.yml",
    "upkeep": f"{WORKFLOWS}/upkeep.yml",
    "dependabot": ".github/dependabot.yml",
}
# what kixit wrote before 0.3: docs.yml's work moved into ci.yml's docs part, python-versions.yml
# became upkeep.yml. Removed when kixit wrote them.
RETIRED = (f"{WORKFLOWS}/docs.yml", f"{WORKFLOWS}/python-versions.yml")
WRITTEN = ("ci", "release", "upkeep")  # the workflows kixit merges into the library's version
# jobs kixit wrote with steps before they became parts: kixit's, not the library's replacement
EARLIER = frozenset({"github-release"})
COMPILED_BACKENDS = ("maturin", "scikit_build_core", "mesonpy")
README_FILES = ("README.md",)
COMPOSE_FILES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
INPUTS = ("compose-file", "docker", "services", "setup")
SERVICE_INPUTS = ("compose-file", "docker", "services")
# Services start on Linux runners only; every runner runs the same pytest. How the tests cope
# is the owner's call: kixit only explains the outline, it sets no standard.
OUTLINE = (
    "      # Services start on Linux runners only; macOS and Windows run the same pytest without them.",
    "      # Making the tests that need them cope is up to you, e.g. a skipif mark on the fixtures",
    "      # that reach them (pytest-fixturised-marker).",
    f"      # The pattern: https://github.com/{CENTRAL}/blob/main/docs/recipes/python-lib/test-services.md",
)


class PythonLib:
    name = "python-lib"
    scope = Scope.PROJECT
    central: str | None = CENTRAL

    def owns(self, text: str) -> bool:
        return _owned(text)

    # -- inspect -----------------------------------------------------------------------------
    def inspect(self, files: ProjectFiles, index: PackageIndex | None) -> Inspection:
        text = files.read("pyproject.toml") or ""
        table = cls.project_table(text)
        found: list[Finding] = []
        name = table.get("name")
        backend = _backend(text)
        create = "project" not in tomllib.loads(text)
        elsewhere = project.kept_elsewhere(text, files.read) if create else None
        packages = project.packages(files.glob) if create else []
        if any(b in backend for b in COMPILED_BACKENDS):
            found.append(
                Finding(
                    "Package",
                    f"{name} · {backend}" if isinstance(name, str) else backend,
                    f"{backend} builds compiled extensions; python-lib handles pure-Python libraries only.",
                    Level.BLOCK,
                )
            )
        elif elsewhere:
            found.append(Finding("Package", "no [project] table", elsewhere, Level.BLOCK))
        elif len(packages) > 1:
            found.append(
                Finding(
                    "Package",
                    "no [project] table",
                    f"several packages ({', '.join(packages)}): describe the library in [project] first",
                    Level.BLOCK,
                )
            )
        elif create:
            found.append(
                Finding(
                    "Package",
                    "no [project] table",
                    f"you'll be asked for the name; `uv init --lib` describes {packages[0]}"
                    if packages
                    else "you'll be asked for the name; `uv init --lib` creates the library",
                    Level.NOTE,
                )
            )
        elif not isinstance(name, str):
            found.append(Finding("Package", "no [project] name", "you'll be asked for it", Level.NOTE))
        else:
            found.append(Finding("Package", f"{name} · {backend or 'no build backend'}"))
        if text and tomllib.loads(text).get("project") is not None:
            found.append(_version_finding(text, backend))

        items = cls.classifiers(text)
        pythons, oses = cls.pythons(items), cls.oses(items)
        requires = table.get("requires-python")
        offered = [] if pythons else project.pythons(requires, date.today())
        dynamic = table.get("dynamic")
        if pythons:
            found.append(
                Finding("Pythons", "  ".join(pythons), "from classifiers, read again on every CI run")
            )
        elif isinstance(dynamic, list) and "classifiers" in dynamic:
            found.append(
                Finding(
                    "Pythons",
                    "dynamic classifiers",
                    "the CI reads them from pyproject.toml: list them there",
                    Level.BLOCK,
                )
            )
        elif not offered:
            found.append(
                Finding(
                    "Pythons",
                    "none declared",
                    f'requires-python = "{requires}" allows no released Python 3',
                    Level.BLOCK,
                )
            )
        else:
            found.append(
                Finding("Pythons", "none declared", "you'll be asked which ones it supports", Level.NOTE)
            )
        found.append(
            Finding(
                "Systems",
                "  ".join(_OS_LABEL[o] for o in oses) or "none declared",
                "from classifiers" if oses else "you'll be asked which ones the library supports",
                Level.OK if oses else Level.NOTE,
            )
        )
        on_pypi = index.exists(name) if index is not None and isinstance(name, str) else None
        if isinstance(name, str):
            found.append(
                Finding(
                    "PyPI",
                    {
                        True: f"{name} · already on PyPI",
                        False: f"{name} · not on PyPI yet",
                        None: "not checked",
                    }[on_pypi],
                    "the first release creates it" if on_pypi is False else "",
                )
            )
        lock = files.read("uv.lock") is not None
        found.append(
            Finding("Lock file", "uv.lock" if lock else "none", "" if lock else "CI resolves fresh each run")
        )
        docs = files.read("mkdocs.yml") is not None
        found.append(
            Finding(
                "Docs",
                "mkdocs.yml" if docs else "none",
                "previews on PRs, / and /main/ on gh-pages" if docs else "",
            )
        )
        changelog = files.read("CHANGELOG.md") is not None
        found.append(
            Finding(
                "Release notes",
                "CHANGELOG.md" if changelog else "generated by GitHub",
                "the section of the released version" if changelog else "from merged PRs",
            )
        )
        configured = tools.configured(text, files.read)
        adding = tools.missing_tables(configured)
        found.append(
            Finding(
                "Lint, format",
                f"ruff · {tools.formatter(configured)}",
                "adds [tool.ruff] to pyproject.toml"
                if "ruff" in adding
                else "from the project's configuration",
                Level.NOTE if "ruff" in adding else Level.OK,
            )
        )
        found.append(
            Finding(
                "Type checker",
                tools.type_checker(configured),
                "adds [tool.ty] to pyproject.toml" if "ty" in adding else "from the project's configuration",
                Level.NOTE if "ty" in adding else Level.OK,
            )
        )
        readme = next((r for r in README_FILES if files.read(r) is not None), "")
        compose = next((c for c in COMPOSE_FILES if files.read(c) is not None), "")
        if compose:
            found.append(Finding("Compose file", compose, "", Level.NOTE))
        foreign = [
            p
            for p in files.glob(f"{WORKFLOWS}/*.y*ml")
            if p not in OWNED.values() and not _owned(files.read(p))
        ]
        retired = [p for p in RETIRED if _owned(files.read(p))]
        for path in foreign:
            found.append(Finding("Existing CI", path, "not written by kixit", Level.WARN))
        if any(f.level is Level.BLOCK for f in found):  # nothing will be asked or added
            found = [f for f in found if f.level is not Level.NOTE]
        facts: dict[str, object] = {
            "name": name if isinstance(name, str) else "",
            "suggested": project.suggested_name(packages[0].rpartition("/")[2] if packages else files.name),
            "create": create,
            "package": packages[0] if packages else None,
            "offered": offered,
            "gitignore": files.read(".gitignore") is not None,
            "pyproject": text,
            "lock": files.read("uv.lock") or "",
            "tables": adding,
            "dependabot": dependabot.kept(files.read(OWNED["dependabot"])),
            "oses": oses,
            "docs": docs,
            "changelog": changelog,
            "compose": compose,
            "foreign": foreign,
            "retired": retired,
            "existing": {OWNED[k]: files.read(OWNED[k]) for k in WRITTEN},
            "readme": readme,
            "readme_text": files.read(readme) if readme else "",
            "on_pypi": on_pypi,
        }
        return Inspection(tuple(found), facts)

    # -- ask ---------------------------------------------------------------------------------
    def ask(self, inspection: Inspection, previous: Answers, prompter: Prompter, customise: bool) -> Answers:
        facts = inspection.facts
        current_oses = _strs(facts["oses"])
        inputs = dict(previous.inputs)
        choices: dict[str, tuple[str, ...]] = {}

        if not facts["name"]:
            choices["name"] = (_ask_name(prompter, str(facts["suggested"])),)
        offered = _strs(facts["offered"])
        if offered:
            picked = prompter.checkbox(
                "Which Python versions does the library support? (written as classifiers)",
                [Choice(v, v, True) for v in offered],
            )
            choices["pythons"] = tuple(picked or offered)

        if customise or not current_oses:
            picked = prompter.checkbox(
                "Which operating systems does the library support? (written as classifiers)",
                [Choice(o, _OS_LABEL[o], o in (current_oses or ["linux"])) for o in cls.ALL_OSES],
            )
            choices["oses"] = tuple(picked or ["linux"])

        if customise:
            inputs = self._ask_services(inputs, str(facts["compose"]), prompter)

        foreign = _strs(facts["foreign"])
        if foreign:
            remove = prompter.checkbox(
                "Remove these workflows? (kixit's ci.yml may cover what they do)",
                [Choice(p, p) for p in foreign],
            )
            choices["remove"] = tuple(remove)
        return Answers({k: v for k, v in inputs.items() if k in INPUTS and v}, choices)

    def _ask_services(self, inputs: dict[str, str], compose: str, prompter: Prompter) -> dict[str, str]:
        ways = prompter.checkbox(
            "How do the tests get the services they need (databases, caches…)?",
            [
                Choice(
                    "compose", "a compose file, started before the tests", bool(inputs.get("compose-file"))
                ),
                Choice(
                    "testcontainers", "Testcontainers: tests start containers themselves", "docker" in inputs
                ),
                Choice(
                    "services", "containers declared here (image, ports, env)", bool(inputs.get("services"))
                ),
            ],
        )
        result = {k: v for k, v in inputs.items() if k not in SERVICE_INPUTS}
        if "compose" in ways:
            result["compose-file"] = prompter.text(
                "Compose file", inputs.get("compose-file") or compose or "compose.yaml"
            )
        if "testcontainers" in ways:
            result["docker"] = "true"
        if "services" in ways:
            while True:
                raw = prompter.text(
                    'Containers as JSON, e.g. {"redis": {"image": "redis:7", "ports": ["6379:6379"]}}',
                    inputs.get("services", ""),
                )
                if _valid_services(raw):
                    result["services"] = json.dumps(json.loads(raw), separators=(",", ":"))
                    break
        setup = prompter.text("Command to run before the tests (empty for none)", inputs.get("setup", ""))
        if setup:
            result["setup"] = setup
        else:
            result.pop("setup", None)
        return result

    # -- render ------------------------------------------------------------------------------
    def render(
        self,
        inspection: Inspection,
        answers: Answers,
        pin: str,
        version: str,
        branch: str,
        slug: str | None,
    ) -> dict[str, str | None]:
        facts = inspection.facts
        context: dict[str, object] = {
            "central": CENTRAL,
            "pin": pin,
            "version": version,
            "branch": branch,
            "name": _name(inspection, answers),
        }
        oses = answers.choices.get("oses") or tuple(_strs(facts["oses"]))
        context["answers"] = _answer_lines(answers, oses)
        existing = facts["existing"]
        assert isinstance(existing, dict)
        files: dict[str, str | None] = {}
        for key in WRITTEN:
            path = OWNED[key]
            rendered = _env().get_template(f"{key}.yml.j2").render(context)
            # the answers are asked again (--customise) or read back: kixit's, not kept as edits
            files[path] = keep.merge(rendered, existing.get(path), CENTRAL, {"checks": INPUTS}, EARLIER)
        files[OWNED["dependabot"]] = _env().get_template("dependabot.yml.j2").render(context) + str(
            facts["dependabot"]
        )
        for path in _strs(facts["retired"]):
            files[path] = None
        text = str(facts["pyproject"])
        readme, readme_text = str(facts["readme"]), str(facts["readme_text"])
        pythons = answers.choices.get("pythons", ())
        if facts["create"]:
            package = facts["package"]
            created = project.create(
                _name(inspection, answers), pythons[0], text, package if isinstance(package, str) else None
            )
            text = created.pop("pyproject.toml")
            created_readme = created.pop("README.md")
            if not readme:
                readme, readme_text = "README.md", created_readme
            if facts["gitignore"]:
                created.pop(".gitignore", None)
            files.update(created)
        elif "name" in answers.choices:
            text = project.with_name(text, _name(inspection, answers))
        if pythons:
            text = cls.with_pythons(text, pythons)
        if "oses" in answers.choices and set(answers.choices["oses"]) != set(_strs(facts["oses"])):
            text = cls.with_oses(text, answers.choices["oses"])
        text = tools.with_tables(text, _strs(facts["tables"]))
        text = versioning.from_tags(text)
        if text != facts["pyproject"]:
            files["pyproject.toml"] = text
        lock = str(facts["lock"])
        if lock and versioning.dynamic(text) and not versioning.dynamic(str(facts["pyproject"])):
            # what `uv lock` changes when the version becomes dynamic; `uv lock --locked` fails otherwise
            files["uv.lock"] = versioning.lock_without_version(lock, _name(inspection, answers))
        if readme:
            wanted = badges.badges(slug, cls.pythons(cls.classifiers(text)), list(oses))
            files[readme] = badges.apply(readme_text, wanted)
        for path in answers.choices.get("remove", ()):
            files[path] = None
        return files

    def previous_answers(self, files: ProjectFiles) -> Answers | None:
        """The inputs ci.yml passes to kixit's checks workflow, hand edits included."""
        text = files.read(OWNED["ci"])
        if text is None or not _owned(text):
            return None
        try:
            checks = yaml.safe_load(text)["jobs"]["checks"]
        except (yaml.YAMLError, KeyError, TypeError):
            return Answers()
        given = checks.get("with") if isinstance(checks, dict) else None
        if not isinstance(given, dict):
            return Answers()
        return Answers({k: _text(v) for k, v in given.items() if k in INPUTS and v not in (None, "")})

    # -- settings and next steps -------------------------------------------------------------
    def settings(self, inspection: Inspection) -> list[WantedSetting]:
        wanted = [
            WantedSetting("environment-pypi", "environment pypi", "v* tags only"),
            WantedSetting(
                "ruleset-required", "ruleset kixit", "require report / report on the default branch"
            ),
            WantedSetting("actions-open-prs", "Actions may open PRs", "on"),
        ]
        if inspection.facts.get("docs"):
            wanted.append(WantedSetting("pages-gh-pages", "Pages", "gh-pages branch"))
        return wanted

    def next_steps(self, inspection: Inspection, answers: Answers, repo_slug: str | None) -> list[NextStep]:
        name = _name(inspection, answers)
        owner, _, repo = (repo_slug or "OWNER/REPO").partition("/")
        values = {
            "owner": owner,
            "repository": repo,
            "workflow_filename": "release.yml",
            "environment": "pypi",
        }
        prefilled = f"https://pypi.org/manage/project/{name}/settings/publishing/?" + urlencode(
            {"provider": "github", **values}
        )
        if inspection.facts.get("on_pypi") is True:
            return [
                NextStep(
                    "One step left: let release.yml publish to PyPI",
                    ("Open it (logged in to PyPI), check the values, click “Add”:", prefilled),
                )
            ]
        pending: tuple[str, ...] = (
            "https://pypi.org/manage/account/publishing/ → “Add a new pending publisher”, GitHub tab:",
            f"  PyPI project name  {name}",
            f"  Owner              {owner}",
            f"  Repository name    {repo}",
            "  Workflow name      release.yml",
            "  Environment name   pypi",
            "⚠ This doesn't reserve the name, and it expires after 30 days if nothing is",
            "  published: release before then.",
        )
        if inspection.facts.get("on_pypi") is None:  # couldn't check: give both ways
            pending = (*pending, "", f"Already on PyPI? Use this pre-filled page instead: {prefilled}")
        return [NextStep(f"One step left: let release.yml create {name} on PyPI", pending)]


def _name(inspection: Inspection, answers: Answers) -> str:
    """The name pyproject.toml gives, else the one answered."""
    return str(inspection.facts["name"]) or answers.choices["name"][0]


def _ask_name(prompter: Prompter, suggested: str) -> str:
    while True:
        name = prompter.text("Name of the library, as on PyPI", suggested).strip()
        if project.NAME.fullmatch(name):
            return name


_OS_LABEL = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}


def _env() -> jinja2.Environment:
    return jinja2.Environment(
        loader=jinja2.FunctionLoader(_template),
        variable_start_string="[[",
        variable_end_string="]]",
        block_start_string="[%",
        block_end_string="%]",
        comment_start_string="[#",
        comment_end_string="#]",
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=jinja2.StrictUndefined,
        autoescape=False,
    )


def _template(name: str) -> str:
    return resources.files("kixit.recipes.python_lib").joinpath("templates", name).read_text(encoding="utf-8")


def _answer_lines(answers: Answers, oses: tuple[str, ...]) -> list[str]:
    lines = [f"      {key}: {_quote(answers.inputs[key])}" for key in INPUTS if key in answers.inputs]
    services = any(key in answers.inputs for key in SERVICE_INPUTS)
    others = any(os != "linux" for os in oses)
    if services and others:
        lines.extend(OUTLINE)
    return lines


def _quote(value: str) -> str:
    if value == "true":  # the boolean docker input
        return value
    return "'" + value.replace("'", "''") + "'"


def _text(value: object) -> str:
    if isinstance(value, bool):  # the boolean docker input
        return "true" if value else ""
    return str(value)


def _valid_services(raw: str) -> bool:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return False
    return isinstance(data, dict) and all(isinstance(v, dict) and "image" in v for v in data.values())


def _version_finding(text: str, backend: str) -> Finding:
    if versioning.supported(text):
        return Finding("Version", "from git tags", "a v1.2.0 tag builds 1.2.0; commits after it, 1.2.1.devN")
    return Finding(
        "Version",
        "in pyproject.toml",
        f"{backend or 'this build backend'} keeps it there: set it before tagging, the tag must match",
        Level.NOTE,
    )


def _backend(text: str) -> str:
    build = tomllib.loads(text).get("build-system", {})
    backend = build.get("build-backend", "") if isinstance(build, dict) else ""
    return backend if isinstance(backend, str) else ""


def _owned(text: str | None) -> bool:
    """A workflow that calls kixit's central workflows: the call itself is the only trace."""
    return text is not None and f"uses: {CENTRAL}/" in text


def _strs(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list | tuple) else []
