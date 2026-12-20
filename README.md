# kixit

CI, releases and docs for a Python library, written once and kept up to date by Dependabot.

```
uvx kixit python-lib
```

## Test services

The tests job runs on every Python × OS your classifiers claim. When your tests need services
(a compose file, containers declared in `ci.yml`, or Testcontainers), those exist on the Linux
runners only. macOS and Windows runners run the same `pytest`, with no services.

kixit stops there: what the tests do without services is your call. One way is
[pytest-fixturised-marker](https://github.com/mde-pach/pytest-fixturised-marker): put the mark on
the fixture that reaches the service, and every test using it, directly or through other
fixtures, inherits it. The tests themselves carry nothing.

```python
import sys

import pytest

needs_services = pytest.mark.skipif(sys.platform != "linux", reason="services run on Linux runners only")


@needs_services
@pytest.fixture
def database() -> Connection:
    return connect(host="localhost", port=5432)
```

Any mark works the same way: mark the fixture `docker` instead, and `pytest -m "not docker"` runs
locally without starting anything.

## The report

Each CI run ends with one report, on the run's page and, for a pull request, as a comment the
CI edits on every run (PRs from forks and Dependabot get a read-only token: there, the report
is on the run's page only). It holds a verdict, coloured chips for tests,
coverage, lint and duration (each compared with the last green run on the base branch), one line
of OS chips per Python version, and a card for each problem. A card's dropdown holds the detail:
failing tests with what was expected and what came instead, lint issues by rule, and new lines
that no test runs. Files, lines, tests, rules and jobs all link to where they point.

Coverage is measured on one cell, the newest Python on Linux, with coverage's own settings from
your `pyproject.toml`: `[tool.coverage.run]` decides what's measured, and
`[tool.coverage.report] fail_under` is the limit that turns the coverage chip red.

To add your own section, upload Markdown from one of your jobs as an artifact named
`report-section-<name>`. The report adds it as it is, after its own cards:

```yaml
- run: |
    mkdir -p bench
    printf '> [!NOTE]\n> #### Benchmarks\n> - parse: %s ms\n' "$PARSE_MS" > bench/bench.md
- uses: actions/upload-artifact@v7
  with: {name: report-section-bench, path: bench}
```

The job must run before the report: add it to the report job's `needs` in `ci.yml`.
