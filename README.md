# kixit

Set up a project once, then keep it set up.

kixit applies **recipes** to a project: the files and repository settings a kind of project needs,
written once and brought up to date by running the same recipe again. It shows every change
before applying it, and what it writes calls shared, versioned building blocks, so updates
arrive as Dependabot pull requests instead of copy-paste.

```
uvx kixit python-lib
```

## Recipes

| Recipe | Sets up |
|---|---|
| [`python-lib`](https://mde-pach.github.io/kixit/recipes/python-lib/) | CI, releases to PyPI, docs and Python-version upkeep for a pure-Python library on GitHub |

`uvx kixit` lists them.

## Documentation

**https://mde-pach.github.io/kixit/**

- [Set up your first project](https://mde-pach.github.io/kixit/tutorial/): a library, from nothing to a green pull request.
- How-to guides: [update a project](https://mde-pach.github.io/kixit/how-to/update/), [publish the first release](https://mde-pach.github.io/kixit/how-to/first-release/), [tests that need services](https://mde-pach.github.io/kixit/how-to/test-services/), [add a section to the report](https://mde-pach.github.io/kixit/how-to/report-section/).
- [How kixit works](https://mde-pach.github.io/kixit/explanation/how-kixit-works/): recipes, central workflows, and why it leaves no trace.
