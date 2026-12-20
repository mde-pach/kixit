# How kixit works

## Recipes

A recipe is what kixit knows about one kind of project: what to look at in it, what to ask, which
files to write and which settings to apply. kixit itself doesn't know what a project needs; it runs
the recipe you name, the same way for every recipe.

## Everything is shown first

kixit inspects the project and says what it found and what the recipe can't handle, then shows
every file change and every setting before applying anything. It reads the project rather than
guessing, and asks only what it can't read.

## Running it again is the update

kixit keeps no state file. What a recipe writes is also how kixit recognises it later, answers
included, so running the recipe again reads them back, works out what the project should look
like now, and shows you the difference. There's no separate update command.

## No trace beyond what the recipe needs

kixit adds nothing to a project for its own sake: no marker, no configuration file. Remove what a
recipe wrote and kixit is gone.
