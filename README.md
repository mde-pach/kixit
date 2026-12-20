# kixit

[![CI](https://github.com/mde-pach/kixit/actions/workflows/ci.yml/badge.svg)](https://github.com/mde-pach/kixit/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20to%203.14-blue)
![OS](https://img.shields.io/badge/os-linux%20%7C%20windows%20%7C%20macos-blue)
![License](https://img.shields.io/github/license/mde-pach/kixit)

Set up a project once, then keep it set up.

kixit applies **recipes** to a project. A recipe knows what a kind of project needs and writes
it; running the same recipe again brings the project up to date. Every change is shown before
it's applied.

```
uvx kixit            # list the recipes
uvx kixit <recipe>   # set a project up, or update it
```

## Recipes

| Recipe | For |
|---|---|
| [`python-lib`](https://mde-pach.github.io/kixit/recipes/python-lib/) | a pure-Python library on GitHub |

## Documentation

**https://mde-pach.github.io/kixit/**
