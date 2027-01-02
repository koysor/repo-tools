# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Layout

The repos folder (`C:\Repos` on Windows) is not a git repository or a monorepo. It is a plain folder of independent sibling repos, each with its own remote (`github.com/koysor/<name>`), virtual environment and tooling. This file is kept in git as `repo-tools/workspace/CLAUDE.md`; the `CLAUDE.md` in the repos folder is a copy written by `repo-tools` (`install-workspace`, which `sync-check.ps1` runs). Edit the git copy and re-run the command, never the copy.

Run git, `uv` and test commands from inside the relevant repo, or point at it with `git -C <repo>` / `uv run --project <repo>`. There is no root-level `pyproject.toml`, so `uv run` from the root has no project to use. A change that spans repos needs a separate commit in each.

To set up a new machine, or update one (tools, GitHub SSH sign-in, cloning every repo, building every `.venv`), follow `repo-tools/SETUP.md`.

| Repo | What it is | Project guidance |
|---|---|---|
| `flash-cards` | Engine for static flash card sites: the app, static build, card checks and reusable deploy workflow. Holds no content | `flash-cards/CLAUDE.md` |
| `maths-python` | Streamlit app of maths and statistics snippets, with `src/maths_lib` | `maths-python/CLAUDE.md` |
| `quant-finance` | Four Streamlit apps on top of the `src/quant_finance` library | `quant-finance/CLAUDE.md` |
| `quant-finance-flash-cards` | Content of the quant flash card site: Markdown cards, their knowledge graph and settings, built and deployed with `flash-cards` | `quant-finance-flash-cards/CLAUDE.md` |
| `repo-tools` | Package and CLI tools for checking and syncing all the sibling repos, machine setup, this file, and the shared `koysor-skills` Claude plugin | `repo-tools/README.md` |

The table lists the public repos only. `repo-tools` is public, so private repos are described in `CLAUDE.private.md` in the repos folder, which is not in git; `install-workspace` appends it to the copy of this file when it exists. Follow the guidance file of the repo you are working in; it takes precedence over this file.

## Shared conventions

- All Python projects use `uv` and Python 3.14: `requires-python = ">=3.14"`, or an exact `==3.14.N` pin where a repo's own guidance says so.
- A repo that must never import from or depend on a sibling repo says so in its own guidance and sets `[tool.repo-tools.conventions] standalone = true` in its `pyproject.toml`, which `check-conventions` enforces.
- Use `uv run <tool>` rather than calling `python`, `pytest` or `ruff` directly. Code in these repos can use 3.14-only syntax that older interpreters reject (for example, unparenthesised `except A, B:`).
- Claude skills used in more than one repo live in `repo-tools/skills/` and are shared through the `koysor-skills` plugin, which `install-workspace` installs at user scope (see `repo-tools/README.md`). Skills specific to one repo stay in that repo's `.claude/skills/<name>/SKILL.md`.
- `maths-python/docs/notation.md` is the guide to the mathematical notation used across the maths and finance repos. Every code change in `maths-python` or `quant-finance` must check it and, if the change adds, removes or redefines a symbol, update it (a separate commit in `maths-python` when the change is elsewhere). Each repo's `CLAUDE.md` has the details.
- On Windows, several repos' guidance and scripts assume a POSIX shell and macOS or Linux tools: the `launch_*.sh` scripts, `source .venv/bin/activate`, `lsof`. Run those through the Bash tool (Git Bash), or use the direct `uv run ...` equivalent; `lsof` needs a Windows substitute.

## Cross-repo status and sync

```powershell
.\repo-tools\sync-check.cmd        # offer to clone missing GitHub repos, fetch, show status of every repo, prompt to sync, then run install-workspace --update
.\repo-tools\sync-check.ps1 -Yes   # same, without the sync prompt
```

On Linux or macOS use `repo-tools/sync-check.sh` (`--yes` to skip the prompt). The scripts live in `repo-tools`. This machine may also have forwarders at `.\sync-check.cmd` / `.\sync-check.ps1` in the repos folder; they are not in git. To run the underlying commands directly (use `python -m repo_tools.<module>` instead of the console script if Windows Application Control blocks `.exe` launchers):

```bash
uv run --project repo-tools repo-status --fetch --root .       # read-only report
uv run --project repo-tools sync-repos --check --root .        # report only; exit 1 if any repo is behind
uv run --project repo-tools install-workspace --update         # refresh this CLAUDE.md copy and the koysor-skills plugin
```

Lint, format, type checks and tests across every Python repo, as one pass/fail table (see `repo-tools/README.md` for per-repo overrides):

```bash
uv run --project repo-tools check-all --root .                      # every repo, every step
uv run --project repo-tools check-all --root . --repo quant-finance # one repo
uv run --project repo-tools repo-status --root . --ci               # git status plus latest GitHub Actions results
```

`repo-status` exit codes are a report rather than a failure: 0 means clean, 1 means something needs committing, pushing, pulling or finishing, and 2 means a repo could not be inspected.

Check every repo against the shared conventions above (README, `requires-python`, committed `uv.lock`, CI workflow, Dependabot, pre-commit, and that standalone repos import nothing from a sibling repo), scan public repos for accidental mentions of private repo names, verify the machine setup, and clone any of the owner's GitHub repos missing from this folder:

```bash
uv run --project repo-tools check-conventions --root .   # read-only table; exit 1 if a check fails
uv run --project repo-tools check-leaks --root . --gh    # scan public repos for private repo names (--staged for hooks)
uv run --project repo-tools doctor --root .              # check git, uv, gh, SSH, claude plugin, and CLAUDE.md
uv run --project repo-tools clone-repos --check --root . # list missing repos; drop --check to clone them
```

Open pull requests across all repos (needs `gh`, logged in):

```bash
uv run --project repo-tools review-prs --check --root .  # summarise every open PR with a merge/review/blocked verdict
uv run --project repo-tools review-prs --root .          # same, then prompt per PR and squash-merge the approved ones
```

The `koysor-skills:review-prs` skill adds a Claude review of each diff on top and merges only what the user selects, via `--merge REPO#N@SHA`. After merging, the local clones are behind; pull with `sync-repos`.

`sync-repos` rebases onto incoming commits rather than merging. Without `--check` it can rewrite local history, and `sync-check -Yes` / `sync-check.sh --yes` passes `--yes` on to it, so it rebases every eligible repo without asking. Both tools discover repos by scanning the parent folder, so a new sibling repo is picked up automatically.

## Developing repo-tools

`repo-tools` has no `CLAUDE.md` of its own.

**`repo-tools` is a public repo. Never name, describe or reference a private sibling repo in anything committed to it:** code, tests, docs, examples and sample output, commit messages, and pull request titles and descriptions. Use public repos or made-up names (`app`, `lib`, `notes`) instead, and keep anything specific to a private repo in that repo or in `CLAUDE.private.md`. Check which repos are private with `gh repo list koysor --json name,visibility`.

Run these from inside `repo-tools`:

```bash
uv sync
uv run pytest
uv run pytest tests/test_sync_repos.py                 # one file
uv run pytest tests/test_repo_status.py::test_clean_repo   # one test
uv run ruff check .
uv run ruff format --check .
uv run ty check
claude plugin validate .                        # plugin and marketplace manifests
uvx --from shellcheck-py shellcheck sync-check.sh
```

- Layout: `src/repo_tools/` holds the installable package (shared helpers `cli.py`, `git.py`, `gh.py`, `pyproject.py`, `workspace.py`, plus the 10 CLI modules exposed as console scripts in `pyproject.toml`, and `check_plugin_version`, which CI runs as a module); `sync-check.{ps1,cmd,sh}` (thin wrappers around `repo_tools.sync_check`); `workspace/CLAUDE.md` (the source of this file); `skills/` plus `.claude-plugin/{plugin,marketplace}.json` (the `koysor-skills` plugin, whose root is the repo root). Bump `version` in `plugin.json` whenever a skill changes, or `claude plugin update` will not pick it up.
- `.gitattributes` keeps `.ps1`/`.cmd` CRLF and `.sh` LF; `sync-check.sh` is committed executable (`git update-index --chmod=+x` on Windows).
- Shared subprocess, discovery, workspace, and CLI helpers live in `repo_tools.{cli,git,gh,pyproject,workspace}`; CLI modules depend only on those shared modules, never on one another.
- Tests for `review_prs` fake `gh` with a callable, tests for `install_workspace` fake `claude`, and tests for `check_all` fake `uv`, so they need no network, GitHub login or Claude Code install.
- Tests build throwaway local bare remotes and clones, so they need no network.
- The ruff rule set is pinned deliberately in `pyproject.toml` because ruff is unpinned in CI. The modules that call git, gh, uv or claude (`git.py`, `gh.py`, `pyproject.py`, `check_all.py`, `doctor.py`, `install_workspace.py`, `sync_check.py`) carry targeted `noqa` comments for the subprocess rules (S603, S607) instead of a blanket ignore.
