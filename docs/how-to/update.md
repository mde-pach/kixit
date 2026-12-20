# Update a project

Run the recipe again:

```
uvx kixit python-lib
```

kixit reads back the answers you gave last time from the files it wrote, compares what it would
write now with what's there, and shows the diff. Confirm, then put the changes through a pull
request as it suggests.

- If nothing changed, it says the project is up to date and writes nothing.
- To answer the questions again (systems, services, setup command), add `--customise`.
- To check in a script whether an update is due, use `--dry-run`: it exits with 1 when something would change.
- To write the files without touching repository settings, add `--no-github`.

Edits you made by hand to the files kixit writes are replaced; the diff shows them before you
confirm.

You don't need to run kixit to get fixes to the shared workflows: Dependabot opens a pull request
when a new version is out.
