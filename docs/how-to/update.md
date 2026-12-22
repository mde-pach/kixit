# Update a project

Run the same recipe again:

```
uvx kixit <recipe>
```

kixit reads back your previous answers from what the recipe wrote, compares what it would write
now with what's there, and shows the difference before applying it.

- If nothing changed, it says the project is up to date and writes nothing.
- To answer the questions again, add `--customise`.
- To check in a script whether an update is due, use `--dry-run`: it exits with 1 when something would change.
- To change files only and leave repository settings alone, add `--no-github`.

What a recipe lets you change in its files is kept; other edits to what it writes are replaced,
and the diff shows them before you confirm. For python-lib, see
[what's yours in its files](../recipes/python-lib/index.md#whats-yours-in-them).

Most updates don't need this command at all: a recipe can ship its improvements through the pinned
commit its files call, which Dependabot moves.
