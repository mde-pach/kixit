# rscode

The [rscode](https://github.com/rokartur/rscode) editor on your machine, set up for Python, TypeScript and
Rust: settings, extensions and the command-line tools they call. Works on macOS, Linux and Windows.

```
uvx kixit rscode [--dry-run] [--yes] [--no-github] [--from FOLDER]
```

| Option | Effect |
|---|---|
| `--dry-run` | Show the plan and stop. Exits with 1 if something would change. |
| `--yes` | No questions: apply everything. |
| `--no-github` | Leave the GitHub CLI's sign-in as it is. |
| `--from` | A setup built from a checkout of rscode-setup, instead of its latest release. |

Run it again to update: it installs the latest release of
[rscode-setup](https://github.com/mde-pach/rscode-setup), where the setup is made and tested inside the
editor on the three systems. The plan names that release. The setup is applied as it was tested: there is
nothing to choose.

## Requirements

- rscode, from [its releases](https://github.com/rokartur/rscode/releases). Quit it before applying: an open
  rscode would undo part of the changes.
- [mise](https://mise.jdx.dev/installing-mise.html), which installs the command-line tools:

| System | Install mise |
|---|---|
| macOS | `brew install mise` |
| Linux | `curl https://mise.run \| sh` |
| Windows | `winget install jdx.mise` |

The first run downloads about 1 GB.

## What it changes

| What | Where |
|---|---|
| Settings: the setup's keys are written, your other keys stay | `~/.rscode/User/settings.json` |
| The tools' list, in a file of its own next to your mise configuration | `~/.config/mise/conf.d/kixit.toml` |
| Ruff's rules for projects without their own | `~/.config/ruff/ruff.toml` (Windows: `%APPDATA%\ruff\ruff.toml`) |
| mise's tools on `PATH`, for your terminal and rscode; nothing if mise is already activated | one line in `~/.zshrc`, `~/.bashrc` (macOS: `~/.bash_profile`) or a file for fish; on Windows, your user `PATH` |
| Extensions, at the tested version | `~/.rscode/extensions` |
| Extensions only some projects need: installed, and off until a project needs them | rscode's list of disabled extensions |
| The GitHub CLI's sign-in, with what the GitHub extensions need: you confirm it in your browser | the GitHub CLI |

Comments in `settings.json` are lost when kixit changes it. Like any file of yours, it is kept as it was
before in `settings.json.bak`.

Models for local completion aren't downloaded: the editor offers them when you first ask for one.

## Not on every system

| | macOS | Linux | Windows |
|---|---|---|---|
| Dockerfile formatting (dockerfmt has no Windows build) | yes | yes | no |
| "Fix with Local Model" on a failing test, which runs an agent in a sandbox | yes | with the packages `bubblewrap`, `socat` and `ripgrep` | no: use Claude |
