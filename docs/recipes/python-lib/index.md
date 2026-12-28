# python-lib

CI, releases, docs and Python-version upkeep for a pure-Python library on GitHub.

- New to it? Follow the [tutorial](tutorial.md).
- Guides: [publish the first release](first-release.md), [tests that need services](test-services.md),
  [add a section to the report](report-section.md).

```
uvx kixit python-lib [--dry-run] [--yes] [--no-github] [--customise] [--path PATH]
```

| Option | Effect |
|---|---|
| `--dry-run` | Show the plan and stop. Exits with 1 if something would change. |
| `--yes` | No questions: apply files and settings with the defaults. |
| `--no-github` | Write the files only; leave repository settings alone. |
| `--customise` | Ask the questions again, with the previous answers as defaults. |
| `--path` | The project to work on (default: the current folder). |

## Requirements

- Project metadata in `[project]`, or none yet. Metadata kept somewhere else (Poetry, Flit, `setup.py`,
  `setup.cfg`) is refused, with what to do: for Poetry, `uvx migrate-to-uv` moves it to `[project]`.
- A single package when there is no `[project]` yet. The root of a uv workspace is refused: run kixit in
  the library's own folder.
- A pure-Python build backend: maturin, scikit-build-core and meson-python are refused.
- For repository settings: a GitHub login (`gh auth login`, or `GH_TOKEN` / `GITHUB_TOKEN`).

## What it reads

| From | Used for |
|---|---|
| Python classifiers | the Pythons tested, read again on every CI run |
| `Operating System` classifiers | the systems tested (`OS Independent`: Linux, macOS, Windows) |
| `uv.lock` | installs use the lock file when there is one |
| Tool configuration (`[tool.X]` in `pyproject.toml`, or the tool's own file) | the formatter and type checker the lint job runs, read again on every CI run |
| `zensical.toml` | docs are built with [Zensical](https://zensical.org) and published when it exists |
| `CHANGELOG.md` | release notes, when it exists |
| PyPI | whether the name is already published |

## Questions

| Question | Written as |
|---|---|
| Name of the library, asked when `[project]` doesn't give one (default: the package's or folder's name) | `name` in `pyproject.toml` |
| Python versions the library supports, asked when no classifier says (default: every released version `requires-python` allows, or without it the versions CPython still supports) | classifiers in `pyproject.toml` |
| Systems the library supports, asked when no `Operating System` classifier says | classifiers in `pyproject.toml` |
| A compose file to start before the tests | `compose-file` in `ci.yml` |
| Containers to start before the tests | `services` in `ci.yml` (JSON: `{name: {image, ports, env, options}}`) |
| Tests start containers themselves | `docker: true` in `ci.yml` |
| A command to run before the tests | `setup` in `ci.yml` |

Services start on Linux runners only: see [tests that need services](test-services.md).

## Files

| File | What it does |
|---|---|
| `.github/workflows/ci.yml` | On pull requests and pushes to the default branch, four parts: `checks` (lint, types, tests), `build`, `docs`, and `report`. With `zensical.toml`, the docs part builds the site, previews each pull request's docs at `/pr-preview/pr-N/` (removed when it closes) and publishes the default branch's at `/main/`; without it, it does nothing. |
| `.github/workflows/release.yml` | On a `v*` tag: builds, publishes to PyPI, creates the GitHub release, and with `zensical.toml` puts the site at `/`. |
| `.github/workflows/upkeep.yml` | Weekly, one pull request for what Dependabot doesn't cover (see [the weekly upkeep](#the-weekly-upkeep)). |
| `.github/dependabot.yml` | Weekly: updates every pinned action, kixit's shared workflows included. An existing file keeps its other entries (pip, docker, other folders) and settings, after kixit's; their comments are not kept. |
| `pyproject.toml` | `[tool.ruff]` when no ruff configuration exists, `[tool.ty]` when no type checker is configured: empty tables at the end, so the project says what its CI enforces. The name, Python and OS classifiers you answered. With uv_build or hatchling, the version from git tags (see [the version](#the-version)). Nothing else changes. Without a `[project]` table, `uv init --lib` writes it, around your package and tool configuration if there are any. |
| `src/<name>/`, `README.md`, `.gitignore` | Only without a `[project]` table, and only those missing: what `uv init --lib` creates. |
| `README.md` | Badges under the title: CI, the Python versions and systems from the classifiers, the license. Each run rewrites them, so they follow the classifiers; your other badges and text are left alone. |

Each workflow calls kixit's shared workflows in `mde-pach/kixit`, pinned to one commit that
Dependabot moves. These files don't depend on what the library has (docs, a changelog, its Pythons):
the shared workflows read that on every run. So they stay as they are, and recipe improvements
arrive with the Dependabot pull request that moves the pin. Files written before kixit 0.3
(`docs.yml`, `python-versions.yml`, the `start` and `preview` jobs) are replaced on the next run.

### What's yours in them

Running kixit again rewrites its own lines and keeps these:

- the `with:` values of a part, the answers among them;
- an `if:` on a part, to switch it off (`if: false`);
- a part replaced by your own job of the same name, without `uses:`;
- your own jobs: in `ci.yml` they go before `report`, and the report waits for those you list in
  its `needs`.

## Examples run as tests

Each ```` ```python ```` block of `README.md` and of the docs folder (`docs/`, or `docs_dir` in `zensical.toml`)
runs as a test on every cell, on the installed wheel, with
[pytest-markdown-docs](https://github.com/modal-labs/pytest-markdown-docs): an example that no longer
works fails CI like a test, and shows in the report. They run apart from your tests, without your
`addopts`.

To show code without running it, add `notest`: ```` ```python notest ```` in `README.md`, and
```` ```{.python notest} ```` in docs built with `pymdownx.superfences`, which renders the other form
as plain text. pytest-markdown-docs' other options work too, like `continuation` to run a block after
the one before it.

## The version

With uv_build or hatchling, the version comes from git tags: a `v1.2.0` tag builds 1.2.0, and the
commits after it build 1.2.1.devN+g&lt;commit&gt;, so each pull request's packages say what they are.
Nothing in the repository holds it.

| In `pyproject.toml` | Why |
|---|---|
| `dynamic = ["version"]`, no `version` | the build reads it |
| `[build-system]` hatchling and hatch-vcs | uv_build can't take a version from tags ([astral-sh/uv#14561](https://github.com/astral-sh/uv/issues/14561)): a uv_build project moves to hatchling, its `[tool.uv.build-backend]` layout written as hatchling's |
| `[tool.hatch.version]` `source = "vcs"` | the version from git; `fallback-version` outside a git repository |
| `[tool.uv]` `cache-keys` | `uv sync` and `uv run` rebuild the project after each commit or tag, so the installed version follows |

Settings of your own in those tables are kept. Other build backends keep their version in
`pyproject.toml`: the release checks that the tag matches it. `uv version` can't change a version
that comes from tags; tag instead.

## The weekly upkeep

Every Monday `upkeep.yml` opens one pull request, `kixit-upkeep`, or updates the one still open. It
opens none when there is nothing to change.

| What | Change |
|---|---|
| A newer CPython than the classifiers' newest | its classifier, when the library's tests pass on it (tested before the pull request opens) |
| Vulnerable dependencies (`uv audit`) | `uv.lock` moved to the first version fixing every advisory; requirements in `pyproject.toml` that still allow the vulnerable version get that version as lower bound, their other clauses kept. A library without `uv.lock` gets no lock. |
| What can't be fixed | listed: no fixed version yet, an upper bound excluding the fix, a project archived or quarantined on the index |
| The latest kixit | its changes to `pyproject.toml`, `README.md` badges and `dependabot.yml`. A change to the workflow files is described instead: GitHub lets no workflow change them, so run `uvx kixit python-lib` for it. |

The pull request's own CI tests the dependency changes.

## Repository settings

| Setting | Value |
|---|---|
| Environment `pypi` | deployments from `v*` tags only |
| Ruleset `kixit` | the default branch requires the `report / report` check |
| Actions may open pull requests | on (for `upkeep.yml`) |
| Pages | the `gh-pages` branch, with `zensical.toml` only |

## CI jobs

| Job | Runs |
|---|---|
| `checks / start` | on pull requests, posts the comment as the run starts |
| `checks / plan` | reads the classifiers into the test matrix: every Python on Linux, the newest on the other systems (without Linux, every Python on the first system) |
| `checks / lint` | `ruff check`; `black --check` when `[tool.black]` is configured, `ruff format --check` otherwise; the first configured of mypy, pyright, basedpyright and ty (`ty` when none is). On the newest Python, with the project's own configuration. |
| `checks / tests (<python>, <os>)` | `pytest` on each cell of the matrix, then the examples of `README.md` and the docs (see [examples run as tests](#examples-run-as-tests)), with the project installed from its wheel as users get it (`uv run --no-editable`), so a file the wheel leaves out fails here rather than after a release. With a flat layout the tests may import the folder instead: the `src` layout avoids that. Coverage on the newest Python on Linux, shown against the repository's files. |
| `docs / decide`, `docs / site` | with `zensical.toml`: `zensical build --clean --strict`. Skipped on a pull request that changes neither `zensical.toml` nor its `docs_dir` (nor Python files, when the site uses mkdocstrings, api-autonav or mkdocs-autoapi). |
| `docs / preview`, `docs / deploy`, `docs / remove` | the pull request's preview (same repository only), the default branch's site at `/main/`, the preview removed when the pull request closes |
| `build / build` | sdist and wheel, `twine check`, `check-wheel-contents`, an import smoke test |
| `report / report` | the report; fails when any other job failed |

## The report

Written to the run's summary and, on pull requests from the same repository, to one comment: posted
as the run starts, rewritten when it ends. Pull requests from forks and from Dependabot get a read-only token, so their
report is on the run's page only.

On a pull request it reads, in this order:

- how to try it: `pip install` and `uv add` lines for the pull request's commit;
- its docs: a loader while they build, then the link to their preview (or the failed build); or
  that they weren't built because the pull request changes no docs;
- a verdict, and chips for tests, coverage, lint, duration, the wheel's size and its import time,
  each compared with the last green run on the base branch: green when good, orange when it could
  be better (a wheel a fifth bigger; an import half and 5 ms slower), red when it failed. The import
  time is each top-level package imported in a fresh interpreter (`python -X importtime`), the
  fastest of 5, on the build job's runner;
- one line per Python version, with a chip per system linking to its job;
- a card per problem, its details in a dropdown: failing tests with what was expected and what came
  instead, lint issues by rule, new lines no test runs;
- the API card: what the pull request breaks in the public API, compared with the base branch, and
  what the next release has to be, compared with the last `v*` tag (major for a break, a minor
  version for a break before 1.0, minor for an addition, patch otherwise), with the breaks and
  additions in dropdowns. It informs and never fails the run. On the default branch, the run's
  summary shows the next release. It's read with [griffe](https://mkdocstrings.github.io/griffe/),
  from the packages under `src/` (else at the top level); public means not starting with `_`, and
  `__all__` when a module has one;
- the Dependencies card: known vulnerabilities in `uv.lock` (`uv audit`), with the first version
  fixing each; dependencies archived or quarantined on the index; and every deprecation warning the
  tests met (on the newest Python, Linux), counted once per place, in a dropdown. It informs: the
  weekly upkeep fixes what it can;
- the sections your own jobs add (see [add a section to the report](report-section.md)).

It's the only comment the CI writes.

Coverage uses coverage's own settings from `pyproject.toml`: `[tool.coverage.run]` decides what's
measured (the tests run on the installed wheel, so it measures the packages the project installs), and `[tool.coverage.report] fail_under` is the limit below which the coverage chip is red.

## How it fits together

The files python-lib writes are short: they say when to run and with which answers, and call
shared workflows in kixit's repository, pinned to a commit:

```yaml
checks:
  uses: mde-pach/kixit/.github/workflows/python-checks.yml@<commit> # v0.1.0
```

The work itself (the test matrix, the lint, the build, the report) lives in one place. When it
improves, Dependabot opens a pull request that moves the pin, and your CI runs the new version on
that pull request before you merge it. Those calls are also how kixit recognises the files later.

GitHub requires checks by name, and a test matrix has one name per cell that changes with the
classifiers, so requiring them one by one goes stale. The report job reads every other job's
result and fails when any of them failed: it's the one check the ruleset requires, and changes
reach the default branch through pull requests whose report passed.
