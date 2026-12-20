# python-lib

CI, releases, docs and Python-version upkeep for a pure-Python library on GitHub.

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

- A `pyproject.toml` with a `[project]` name and `Programming Language :: Python :: 3.x` classifiers.
- A pure-Python build backend: maturin, scikit-build-core and meson-python are refused.
- For repository settings: a GitHub login (`gh auth login`, or `GH_TOKEN` / `GITHUB_TOKEN`).

## What it reads

| From | Used for |
|---|---|
| Python classifiers | the Pythons tested, read again on every CI run |
| `Operating System` classifiers | the systems tested (`OS Independent`: Linux, macOS, Windows) |
| `uv.lock` | installs use the lock file when there is one |
| `mkdocs.yml` | docs are built and published when it exists |
| `CHANGELOG.md` | release notes, when it exists |
| PyPI | whether the name is already published |

## Questions

| Question | Written as |
|---|---|
| Systems the library supports, asked when no `Operating System` classifier says | classifiers in `pyproject.toml` |
| A compose file to start before the tests | `compose-file` in `ci.yml` |
| Containers to start before the tests | `services` in `ci.yml` (JSON: `{name: {image, ports, env, options}}`) |
| Tests start containers themselves | `docker: true` in `ci.yml` |
| A command to run before the tests | `setup` in `ci.yml` |

Services start on Linux runners only: see [tests that need services](../how-to/test-services.md).

## Files

| File | What it does |
|---|---|
| `.github/workflows/ci.yml` | On pull requests and pushes to the default branch: lint, tests, build, report. |
| `.github/workflows/release.yml` | On a `v*` tag: builds, publishes to PyPI, creates the GitHub release. |
| `.github/workflows/docs.yml` | With `mkdocs.yml` only: the site on `gh-pages`, `/` for the latest release, `/main/` for the default branch, `/pr-preview/pr-N/` per pull request. |
| `.github/workflows/python-versions.yml` | Weekly: tests the newest CPython and, if green, opens a pull request adding its classifier. |
| `.github/dependabot.yml` | Weekly: updates every pinned action, kixit's shared workflows included. |

Each workflow calls the matching shared workflow in `mde-pach/kixit`, pinned to a commit.

## Repository settings

| Setting | Value |
|---|---|
| Environment `pypi` | deployments from `v*` tags only |
| Ruleset `kixit` | the default branch requires the `report / report` check |
| Actions may open pull requests | on (for `python-versions.yml`) |
| Pages | the `gh-pages` branch, with `mkdocs.yml` only |

## CI jobs

| Job | Runs |
|---|---|
| `checks / plan` | reads the classifiers into the test matrix |
| `checks / lint` | `ruff check`, `ruff format --check`, `ty check`, on the newest Python |
| `checks / tests (<python>, <os>)` | `pytest` on each Python × system; coverage on the newest Python on Linux |
| `build / build` | sdist and wheel, `twine check`, `check-wheel-contents`, an import smoke test |
| `report / report` | the report; fails when any other job failed |

## The report

Written to the run's summary and, on pull requests from the same repository, to one comment the CI
edits on every run. Pull requests from forks and from Dependabot get a read-only token, so their
report is on the run's page only.

It shows:

- a verdict, and chips for tests, coverage, lint and duration, each compared with the last green
  run on the base branch: green when good, orange when it could be better, red when it failed;
- one line per Python version, with a chip per system linking to its job;
- a card per problem, its details in a dropdown: failing tests with what was expected and what came
  instead, lint issues by rule, new lines no test runs;
- the sections your own jobs add (see [add a section to the report](../how-to/report-section.md)).

Coverage uses coverage's own settings from `pyproject.toml`: `[tool.coverage.run]` decides what's
measured, and `[tool.coverage.report] fail_under` is the limit below which the coverage chip is red.
