# kixit

[![CI](https://github.com/mde-pach/kixit/actions/workflows/ci.yml/badge.svg)](https://github.com/mde-pach/kixit/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20to%203.14-blue)
![OS](https://img.shields.io/badge/os-linux%20%7C%20windows%20%7C%20macos-blue)
![License](https://img.shields.io/github/license/mde-pach/kixit)

Set up a project or a machine once, then keep it set up.

kixit applies **recipes**. A recipe knows what a kind of project, or a tool on your machine, needs
and writes it; running the same recipe again brings it up to date. Every change is shown before
it's applied.

```
uvx kixit            # list the recipes
uvx kixit <recipe>   # set it up, or update it
```

## Recipes

| Recipe | For |
|---|---|
| [`python-lib`](https://mde-pach.github.io/kixit/recipes/python-lib/) | a pure-Python library on GitHub |
| [`rscode`](https://mde-pach.github.io/kixit/recipes/rscode/) | the rscode editor on your machine, for Python, TypeScript and Rust |

## Documentation

**https://mde-pach.github.io/kixit/**
