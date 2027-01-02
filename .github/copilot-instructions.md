# Copilot instructions

## Public repository

**`repo-tools` is a public repo. Never name, describe or reference a private sibling repo in anything committed to it:** code, tests, docs, examples and sample output, commit messages, and pull request titles and descriptions. Use public repos or made-up names (`app`, `lib`, `notes`) instead, and keep anything specific to a private repo in that repo or in `CLAUDE.private.md`. Check which repos are private with `gh repo list koysor --json name,visibility`.

## Commands

The package uses only the Python standard library at runtime; packaging uses
`hatchling`, and development dependencies are managed with `uv` (Python 3.14).

```bash
uv sync
uv run repo-status
uv run sync-repos --check
uv run check-all
uv run check-conventions
uv run check-leaks
uv run clone-repos --check
uv run doctor
uv run review-prs --check
uv run install-workspace --check
uv run pytest
uv run pytest tests/test_sync_repos.py
uv run pytest tests/test_sync_repos.py::test_name
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

Use `uv run python -m repo_tools.<module>` instead of a console script if
Windows Application Control blocks `.exe` launchers.

Use the corresponding test module or pytest node ID for focused tests. The
tests create temporary local repositories and bare remotes, so they do not
need network access.

## Architecture and conventions

Code lives under `src/repo_tools/`:

- Shared helpers: `cli.py` (`add_root_argument`, `Choice`, `last_line`, integer
  validators, `REPO_ROOT`/`DEFAULT_ROOT`), `git.py` (git subprocess wrapper,
  discovery, `Commit`, `RepoError`, `fetch_prune`, `in_progress_operation`),
  `gh.py` (`gh` wrapper, `gh_json`, `github_slug`, `repo_slug`, `GhError`), and
  `pyproject.py` (`read_pyproject`, `dependency_names`, `normalise_name`,
  `child_env`, `run_uv_sync`), and `workspace.py` (`render_workspace_claude`,
  `local_plugin_version`, `compare_versions`).
- CLI modules (registered under `[project.scripts]` in `pyproject.toml`):
  - `repo_tools/repo_status.py` (`repo-status`): read-only branch/upstream/working-tree
    status and optional `--ci` workflow status (`--fetch` updates remote refs).
  - `repo_tools/sync_repos.py` (`sync-repos`): fetch/report/optional rebase onto the exact
    reported upstream commit, aborting conflicted rebases and skipping dirty
    repos unless `--autostash`.
  - `repo_tools/sync_check.py` (`sync-check`): full workflow orchestrator invoked by thin
    `sync-check.{sh,ps1,cmd}` wrappers.
  - `repo_tools/check_all.py` (`check-all`): runs lint, format, type checks, and tests
    across Python sibling repos via `uv run --no-sync python -m <tool>`.
  - `repo_tools/check_conventions.py` (`check-conventions`): checks sibling repos against
    `workspace/CLAUDE.md`.
  - `repo_tools/check_leaks.py` (`check-leaks`): scans public repos (or `--staged` diff)
    for accidental mentions of private sibling repo names.
  - `repo_tools/clone_repos.py` (`clone-repos`): clones missing GitHub repos via `gh`.
  - `repo_tools/doctor.py` (`doctor`): verifies local machine setup against `SETUP.md`.
  - `repo_tools/review_prs.py` (`review-prs`): summarises open PRs and squash-merges
    approved ones with `--match-head-commit`.
  - `repo_tools/install_workspace.py` (`install-workspace`): copies `workspace/CLAUDE.md`
    to the parent folder and installs/updates the `koysor-skills` plugin.

Keep CLI modules depending only on the shared modules, never on each other.
Keep report rendering and decision logic separable from subprocess calls so
tests can inject output, runner, and prompt functions. Avoid destructive side
effects in status-reporting paths.

`sync-check.ps1`/`.cmd` (Windows) and `sync-check.sh` (Linux/macOS) are thin
wrappers calling `python -m repo_tools.sync_check` against the parent directory.
