# kixit

Set up a project once, then keep it set up.

kixit applies **recipes** to a project. A recipe knows what a kind of project needs and writes
it; running the same recipe again brings the project up to date. Before changing anything, kixit
shows what it found in the project and every change it would make, and waits for your go.

```
uvx kixit            # list the recipes
uvx kixit <recipe>   # set a project up, or update it
```

## Recipes

| Recipe | For |
|---|---|
| [python-lib](recipes/python-lib/index.md) | a pure-Python library on GitHub |

Each recipe has its own pages: what it sets up, a tutorial, and guides for its tasks.

## Where to go next

- [How kixit works](explanation/how-kixit-works.md): what every recipe has in common.
- [Update a project](how-to/update.md): run the recipe again.
