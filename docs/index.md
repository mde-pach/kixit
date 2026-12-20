# kixit

Set up a project once, then keep it set up.

kixit applies **recipes** to a project. A recipe knows what a kind of project needs (workflow
files, repository settings) and writes it for you. Run the same recipe again later and it
brings the project up to date: that's the whole update story.

```
uvx kixit python-lib
```

Before changing anything, kixit shows what it found in the project and the diff of every file it
would write, and waits for your go.

## Recipes

[python-lib](recipes/python-lib.md)
:   CI on every Python × OS your classifiers claim, a report on each pull request, releases to
    PyPI with trusted publishing, docs on GitHub Pages, and a pull request when a new Python is out.
    For a pure-Python library on GitHub.

`uvx kixit` lists the recipes.

## Where to go next

- New here? [Set up your first project](tutorial.md).
- Something to get done? The how-to guides cover [updating](how-to/update.md),
  [the first release](how-to/first-release.md), [tests that need services](how-to/test-services.md)
  and [adding to the report](how-to/report-section.md).
- Looking up what a recipe writes and asks? See [python-lib](recipes/python-lib.md).
- Wondering how it fits together? Read [how kixit works](explanation/how-kixit-works.md).
