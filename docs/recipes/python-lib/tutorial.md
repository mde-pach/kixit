# Tutorial: set up a library

In this tutorial you'll give a small Python library its CI with the `python-lib` recipe, and
watch the first pull request go green with its report.

You need:

- [uv](https://docs.astral.sh/uv/) and the [GitHub CLI](https://cli.github.com/), logged in with `gh auth login`;
- a pure-Python library in a GitHub repository you own.

## Run the recipe

From the project's folder:

```
uvx kixit python-lib
```

kixit first shows what it found: the package, the Pythons and systems from your classifiers,
the lock file, whether the name is taken on PyPI. Then it asks whether your tests need
services, and anything `pyproject.toml` doesn't say yet: the name, the Python versions, the systems.
Take the defaults for now.

Next it pages the diff of each file it would write. Read through them, then confirm. kixit writes
the files and applies the repository settings it listed, among them a ruleset: from now on, the
default branch only takes changes through pull requests whose report passed.

## Open the pull request

kixit ends with the command to put the changes on a branch:

```
git switch -c ci && git add -A && git commit -m "ci: kixit" && git push -u origin ci
```

Open a pull request from that branch. The CI starts: lint, then your tests on every Python and
system, the build, and last the report.

## Read the report

As the run starts, a comment appears on the pull request with the commands to install its version.
When the run ends, the comment adds a verdict, coloured chips for tests, coverage, lint, duration,
the wheel's size and its import time,
one line per Python version with a chip per system, and a card for anything that needs attention.
Every chip and file in it is a link.

Once the verdict says **Ready to merge**, merge the pull request.

Your library now has its CI. Next time you run `uvx kixit python-lib`, kixit updates what it
wrote; see [update a project](../../how-to/update.md). Before the first release, follow
[publish the first release](first-release.md).
