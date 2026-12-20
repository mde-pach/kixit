# How kixit works

## Recipes write little, and call a lot

A recipe doesn't paste hundreds of lines of workflow into your repository. The files it writes are
short: they say when to run and with which answers, and call shared workflows that live in kixit's
own repository, pinned to a commit:

```yaml
checks:
  uses: mde-pach/kixit/.github/workflows/python-checks.yml@<commit> # v0.1.0
```

The work itself (the test matrix, the lint, the build, the report) lives in one place. When it
improves, Dependabot opens a pull request in your repository that moves the pin, and your CI runs
the new version on that pull request before you merge it.

## Running it again is the update

kixit keeps no state file and leaves nothing in your repository but what each recipe needs:
the calls to its shared workflows are how it recognises its own files. Your answers live in those
files too, as the inputs they pass, so running the recipe again reads them back, renders the files
anew, and shows you the difference. There's no separate update command, and no lock-in: delete the
files and kixit is gone.

## Everything is shown first

kixit inspects the project, says what it found and what it can't handle, and pages the diff of
every file and the list of every setting before changing anything. It reads the project rather
than guessing: the Pythons come from your classifiers, the docs from `mkdocs.yml`, the lock file
from `uv.lock`.

## One check guards the default branch

GitHub requires checks by name. A test matrix has one name per cell, and the names change when the
classifiers do, so requiring them one by one goes stale. The report job reads every other job's
result and fails when any of them failed, so it's the one check the ruleset requires. Changes then
reach the default branch through pull requests whose report passed.
