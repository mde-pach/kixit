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

Edits you made by hand to what the recipe writes are replaced; the diff shows them before you
confirm.
