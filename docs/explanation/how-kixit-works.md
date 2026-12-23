# How kixit works

## Recipes

A recipe is what kixit knows about one kind of project: what to look at in it, what to ask, which
files to write and which settings to apply. kixit itself doesn't know what a project needs; it runs
the recipe you name, the same way for every recipe.

Most recipes set up the project you run them in. A recipe can also set up your machine (rscode): it
then writes in your own files and installs tools, whatever folder you run it from.

## Everything is shown first

kixit inspects the project and says what it found and what the recipe can't handle, then shows
every file change and every setting before applying anything. It reads the project rather than
guessing, and asks only what it can't read.

## Running it again is the update

kixit keeps no state file. What a recipe writes is also how kixit recognises it later, answers
included, so running the recipe again reads them back, works out what the project should look
like now, and shows you the difference. There's no separate update command.

A recipe can also keep the files it writes from needing that run. Its workflows only call kixit's
shared ones, pinned to a commit: Dependabot moves the pin, and the improvements come with it. A
workflow can't rewrite workflow files (GitHub gives no workflow that right), so anything a recipe
put in them directly would wait for someone to run kixit again.

## No trace beyond what the recipe needs

kixit adds nothing to a project for its own sake: no marker, no configuration file. Remove what a
recipe wrote and kixit is gone.

On a machine, where no git history keeps the previous version, a file of yours is copied next to
itself as `<name>.bak` before kixit first changes it.
