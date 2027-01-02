# repo-tools

CLI tools for working across a folder of sibling git repos, packaged under `src/repo_tools/`.

**New machine, or updating one?** Follow [SETUP.md](SETUP.md): it installs the tools, signs in to GitHub with an SSH key, clones every repo and builds every `.venv`, on Windows or Linux.

Each tool is installed as a console script in `pyproject.toml` (for example `uv run --project repo-tools repo-status`), and can also be run as a module (`uv run --project repo-tools python -m repo_tools.repo_status`), which avoids `.exe` launchers on Windows if Application Control blocks them.

## sync-check

`sync-check` runs the workflow below against the parent folder in one go via `src/repo_tools/sync_check.py` (wrapped by `sync-check.sh`, `sync-check.ps1`, and `sync-check.cmd`): `clone-repos` (which asks before cloning any GitHub repo missing from the folder; skipped if `gh` is not installed), then `repo-status --fetch`, then asks whether to run `sync-repos --no-fetch`, then `install-workspace --update`. `-Yes` / `--yes` does not apply to cloning. Pass `-Ci` / `--ci` to include GitHub Actions CI status, `-UvSync` / `--uv-sync` to run `uv sync` in cloned or updated repos when dependencies changed, and `-Autostash` / `--autostash` to pass `--autostash` to `sync-repos`.

```powershell
# Windows, from the repos folder
.\repo-tools\sync-check.cmd                     # or sync-check.ps1
.\repo-tools\sync-check.ps1 -Yes -Ci -UvSync   # sync without prompting, include CI, and update .venvs
```

```bash
# Linux / macOS, from anywhere
repo-tools/sync-check.sh
repo-tools/sync-check.sh --yes --ci --uv-sync  # sync without prompting, include CI, and update .venvs
```

Without an interactive console it skips the sync prompt and does not sync unless `-Yes` / `--yes` is given. On an interactive console or terminal, both `sync-check.ps1` and `sync-check.sh` end with a completion animation listing what each step did (status checked, synced or skipped, workspace updated, or which step failed), then wait for a key press so a double-clicked window stays open. Both exit with `install-workspace`'s exit code. To keep running `.\sync-check.cmd` from the repos folder itself, add a forwarder there containing `@call "%~dp0repo-tools\sync-check.cmd" %*`.

## repo-status

Shows detailed git status for every git repo next to this one, without changing anything: branch, ahead/behind the upstream, staged, unstaged, untracked and conflicted files, diffstat for tracked edits, stashes, any rebase/merge left half-finished, and the last commit. Clean repos are listed by name on one line, annotated when clean cannot be taken at face value (detached HEAD, no upstream, upstream gone, stashes).

```bash
uv run repo-status                # report from the last fetch
uv run repo-status --repo app     # one repo; repeat --repo for more
uv run repo-status --dirty        # show only repos with uncommitted changes
uv run repo-status --json         # machine-readable JSON report
uv run repo-status --fetch        # fetch first so ahead/behind is current
uv run repo-status --max-files 0  # list every file (default: 10 per category)
uv run repo-status --root PATH    # scan PATH instead of this repo's parent (bare --root: the parent)
uv run repo-status --ci           # also show each repo's latest GitHub Actions results
```

Exit codes: 0 everything clean, 1 something to commit, push, pull or finish (or, with `--ci`, a failing workflow), 2 a repo could not be inspected (takes precedence), 130 interrupted. Stashes are shown but do not make a repo unclean. It reuses the shared helpers in `repo_tools.{cli,gh,git}`.

### CI status (`--ci`)

With `--ci`, each repo whose `origin` is on GitHub gets one line showing the latest run of every workflow on its branch, via `gh run list` (so `gh` must be installed and logged in):

```text
CI (latest run of each workflow):
  maths-python    passing  5 workflows
  quant-finance   failing  failing Tests; running Deploy to EC2
    Tests: failure  https://github.com/koysor/quant-finance/actions/runs/...
  notes           no runs
```

- The overall result is the worst across workflows: failing, then running, then cancelled, then passing. Success, skipped and neutral all count as passing. Failing workflows are listed with a link to the run.
- "(nothing has run on abc1234 yet)" means no workflow has a run on the commit at the upstream branch: CI is still queued, or that push did not trigger it. A single workflow that skipped a commit because of path filters is normal and is not flagged.
- A repo with no `origin`, or one not on GitHub, is shown as "not checked". A detached HEAD is not checked. If `gh` fails for a repo, it goes under "Needs attention" and the exit code is 2.

## check-all

Runs lint, format, type checks and tests in every sibling repo with a `pyproject.toml` and prints one pass/fail table, followed by the end of the output of each failed step. Nothing is fixed or committed.

```bash
uv run check-all                        # every repo, every step
uv run check-all --repo quant-finance   # one repo; repeat --repo for more
uv run check-all --dirty                # only repos with uncommitted edits or unpushed commits
uv run check-all --no-sync              # skip uv sync --locked and run checks directly
uv run check-all --json                 # machine-readable JSON report
uv run check-all --steps lint,types     # a subset of lint,format,types,tests
uv run check-all --jobs 1               # one repo at a time (default: 4 at once)
uv run check-all --timeout 300          # seconds per step (default: 900)
uv run check-all --tail 0               # show all output of failed steps (default: last 20 lines)
```

```text
repo                       sync     lint     format   types    tests    time
maths-python               pass     pass     FAIL     -        pass     30s
quant-finance              pass     pass     pass     pass     pass     145s
```

Each repo first runs `uv sync --locked`. This fails if `uv.lock` is out of date with `pyproject.toml`, and it brings `.venv` in line with the lock file, as `uv run` would. The steps then run under `uv run --no-sync`, one after another, and a failing step does not stop the later ones. Each command is chosen from the repo's dependencies:

| Step | Command | When |
|---|---|---|
| lint | `ruff check .` | ruff is a dependency |
| format | `ruff format --check .` | ruff is a dependency |
| types | `ty check`, else `mypy src` (`mypy .` without `src/`; bare `mypy` when `[tool.mypy]` sets `files`) | ty or mypy is a dependency |
| tests | `pytest` | pytest is a dependency and the repo has `tests/` or `[tool.pytest.ini_options] testpaths` |

A step that does not apply shows as `-` and is listed under "Skipped" with the reason. If pytest collects no tests, that is also a skip. A repo can override any command, or switch a step off, in its own `pyproject.toml`:

```toml
[tool.repo-tools.check-all]
lint = ["ruff", "check", "src", "tests"]   # run under `uv run --no-sync`
types = false
```

A command that starts with a Python tool (`ruff`, `ty`, `mypy`, `pytest`, `black`, `isort`, `flake8` or `pylint`) runs as `python -m <tool> ...`, so `ruff check .` becomes `uv run --no-sync python -m ruff check .`. This avoids the tool's `.exe` launcher in `.venv\Scripts`, which Windows Application Control can block (`os error 4551`). Any other command, such as a shell script, runs as written.

| Code | Meaning |
|---|---|
| 0 | Every step that applies passed |
| 1 | A step failed |
| 2 | A step could not be run (timeout, uv missing, unreadable `pyproject.toml`, bad override) or `--repo` named an unknown repo; takes precedence over 1 |
| 130 | Interrupted with Ctrl-C |

## check-conventions

Checks every git repo in the parent folder against the shared conventions in `workspace/CLAUDE.md` and prints one table. It is read-only: it never fixes or commits anything.

```bash
uv run check-conventions                   # every repo
uv run check-conventions --repo maths-python  # one repo; repeat --repo for more
uv run check-conventions --json            # machine-readable JSON report
uv run check-conventions --root PATH       # scan PATH instead of this repo's parent
```

| Check | Applies to | Passes when |
|---|---|---|
| `readme` | every repo | `README.md` exists |
| `python` | repos with a `pyproject.toml` | `requires-python` is `>=3.14`, or pins an exact `==3.14.N`; with an exact pin, `.python-version` (if present) says the same version |
| `lock` | repos with a `pyproject.toml` | `uv.lock` exists and is committed |
| `ci` | repos with a `pyproject.toml` | `.github/workflows` has a `.yml` or `.yaml` workflow |
| `dependabot` | repos with a `pyproject.toml` | `.github/dependabot.yml` exists |
| `pre-commit` | repos with a `pyproject.toml` | `.pre-commit-config.yaml` exists and its git hook is installed (missing config or uninstalled hook is a warning, not a failure) |
| `standalone` | repos whose `pyproject.toml` sets `[tool.repo-tools.conventions] standalone = true` | no `.py` file or notebook code cell imports a sibling repo's package, and `pyproject.toml` does not depend on a sibling project. A sibling package is a `src/` folder with an `__init__.py`, or a project name with dashes as underscores. Hidden folders such as `.venv` are skipped |

Exit codes: 0 no failures (warnings allowed), 1 at least one check failed, 2 `--repo` named an unknown repo, `--root` is not a folder, or git is missing. A cell shows `-` where a check does not apply.

## check-leaks

Scans public sibling repos for accidental mentions of private sibling repo names (or custom forbidden terms). It reads names from `<root>/.private-repos` (if present, one name per line, `#` comments ignored), `--names-file`, repeatable `--name` flags, and/or `--gh` (`gh repo list --json name,visibility`). Repos whose own name is in the private denylist are skipped automatically unless named with `--repo`.

```bash
uv run check-leaks                        # scan tracked files using <root>/.private-repos
uv run check-leaks --gh                   # also pull private repo names from GitHub
uv run check-leaks --staged               # scan only added lines in the staged git diff (for hooks)
uv run check-leaks --repo app --name lib  # scan one repo for specific terms
uv run check-leaks --json                 # machine-readable JSON report
```

Exit codes: 0 no leaks found (or no private names configured), 1 at least one match found, 2 missing tool, missing explicit `--names-file`, unknown `--repo`, or `gh` failure.

## doctor

Automates the [SETUP.md](SETUP.md) final check table: verifies `git >= 2.21`, `uv`, `gh` auth and required scopes (`repo`, `read:org`, `workflow`), SSH push access (`git push --dry-run`), optional `claude` CLI + `koysor-skills` plugin version, `<root>/CLAUDE.md` freshness, and sibling repo discovery.

```bash
uv run doctor            # run every check
uv run doctor --offline  # skip the SSH push dry-run
uv run doctor --json     # machine-readable JSON report
```

Exit codes: 0 no failures (warnings/skips allowed), 1 at least one check failed, 2 `--root` is not a folder.

## clone-repos

Clones the GitHub repos that are missing from the repos folder, for example on a new machine after cloning repo-tools. It lists the owner's repos with `gh repo list` (archived repos and forks left out), compares them with the git repos in the parent folder, shows which are missing, asks once, then clones them.

```bash
uv run clone-repos                  # list, ask, clone
uv run clone-repos --check          # report only; exit 1 if any repo is missing
uv run clone-repos --yes            # clone without asking
uv run clone-repos --uv-sync        # run uv sync in cloned repos with pyproject.toml
uv run clone-repos --owner NAME     # another GitHub user or organisation
uv run clone-repos --root PATH      # clone into PATH instead of this repo's parent
```

- The owner defaults to the owner of repo-tools' `origin`, and clones use the same protocol (ssh or https) as that `origin`.
- An existing repo is never touched. A folder with a missing repo's name that is not a git repo is reported and left alone.
- After cloning, it lists the clones that have a `pyproject.toml` that need `uv sync` (or runs `uv sync` automatically with `--uv-sync`).
- Without a terminal the script behaves like `--check` unless `--yes` is given. It needs `gh`, logged in with `gh auth login`, and reuses the shared helpers in `repo_tools.{cli,gh,git,pyproject}`.

Exit codes: 0 nothing missing, or everything cloned; 1 `--check` found a missing repo, you declined, a clone failed, or a folder was in the way; 2 git or gh is missing, `gh` failed (for example, not logged in), or the owner could not be worked out from `origin`.

## sync-repos

Checks every git repo next to this one for commits that exist on the remote but not locally, shows what is incoming, and offers to rebase onto the incoming commits.

```bash
uv run sync-repos                  # fetch, report, then prompt per repo
uv run sync-repos --repo app       # one repo; repeat --repo for more
uv run sync-repos --check          # report only; exit 1 if any repo is behind
uv run sync-repos --yes            # pull every eligible repo without asking
uv run sync-repos --autostash      # temporarily stash uncommitted edits around rebase
uv run sync-repos --uv-sync        # run uv sync when pyproject.toml or uv.lock changed
uv run sync-repos --cleanup-gone   # offer to switch clean gone-upstream branches to default and delete with -d
uv run sync-repos --root PATH      # scan PATH instead of this repo's parent (bare --root: the parent)
uv run sync-repos --no-fetch       # compare against the last fetch
```

It works from anywhere with `uv run --project <path to repo-tools> sync-repos`.

### What it does

1. Finds the git repos in the parent directory (or `--root`) and runs `git fetch --prune` in each, in parallel.
2. For each repo that is behind its upstream, lists the incoming commits (hash, date, author, subject) and a diffstat.
3. Asks `Rebase <repo> onto <upstream>? [y/N/a(ll)/q(uit)]`, defaulting to no.
4. Runs `git rebase --rebase-merges <sha>` for the repos you approve, where `<sha>` is the exact upstream commit it showed you (commits pushed since the report are not pulled, and `pull.*` config is ignored), then prints a summary: old and new commit, commits pulled, files changed, and a reminder to run `uv sync` when `pyproject.toml` or `uv.lock` changed.

### Safety

- Repos with uncommitted changes are skipped and reported; nothing is stashed.
- A repo with unpushed local commits is flagged, and the prompt warns that they will be rebased.
- If a rebase hits conflicts it is aborted with `git rebase --abort`, so no repo is left mid-rebase. The summary reports it and the exit code is 1.
- A repo that is already mid-rebase, merge, cherry-pick, revert or bisect is reported under "Needs attention" and never touched.
- If any git command fails or times out, the repo is reported under "Needs attention" instead of being treated as clean or up to date.
- Git runs with stdin closed and no controlling terminal, so credential and ssh prompts fail rather than hang.
- Repos with no upstream, a detached HEAD, or a failed fetch are listed under "Needs attention".
- Without a terminal (piped input, cron) the script behaves like `--check` unless `--yes` is given.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Nothing behind, or everything approved was pulled |
| 1 | `--check` found a repo behind, or a rebase failed or hit a conflict |
| 2 | `--check` could not check a repo (fetch failed, no upstream, detached HEAD, ...), or git is missing; takes precedence over 1 |
| 130 | Interrupted with Ctrl-C (the summary of repos already updated is still printed) |

Requires git 2.21 or newer.

## review-prs

Lists the open pull requests of every sibling repo whose `origin` is on GitHub, summarises each one, recommends whether to merge it, asks per pull request, and squash-merges the ones you approve. It talks to GitHub through the [GitHub CLI](https://cli.github.com/), so `gh` must be installed and logged in (`gh auth login`).

```bash
uv run review-prs                  # report, then prompt per PR (default no)
uv run review-prs --repo app       # one repo; repeat --repo for more
uv run review-prs --check          # report only; never merges
uv run review-prs --yes            # merge every PR recommended for merge, without asking
uv run review-prs --json           # report as JSON; never merges
uv run review-prs --merge maths-python#9@<head sha> ...   # merge exactly these (sha may be shortened to 7+ hex digits)
uv run review-prs --max-files 0    # list every changed file (default: 10 per PR)
uv run review-prs --root PATH      # scan PATH instead of this repo's parent (bare --root: the parent)
```

For each PR the report shows the title, author, branch, size, age, changed files, CI checks and a verdict with its reasons:

| Verdict | When | Offered? |
|---|---|---|
| **merge** | Opened by a bot (e.g. Dependabot), not a draft, merges cleanly, every check passed or was skipped | Yes, recommended |
| **review** | Checks still running, no checks at all, mergeability not yet known, branch behind or protected, or opened by a person | Yes, flagged "needs review" |
| **blocked** | Draft, merge conflicts, a failed check, or changes requested | No |

At the prompt, `a(ll)` merges this PR and every remaining **merge**-verdict PR; **review** PRs are still asked about one by one. `--yes` merges **merge**-verdict PRs only.

### Safety

- Merges are `gh pr merge --squash --delete-branch --match-head-commit <sha>`, where `<sha>` is the head commit shown in the report: if anyone pushes after the report, GitHub refuses the merge.
- `-R owner/name` is always passed, so gh never checks out, pulls or deletes branches in your local clones. After merging, the summary reminds you to pull with `sync-repos`.
- `--merge REPO#N@SHA` re-fetches each PR first and skips it if its head is no longer `SHA` or it is now blocked. The `merge_arg` field of `--json` gives the exact argument.
- A repo with no `origin`, a non-GitHub origin, or a failing `gh` call is listed under "Needs attention" instead of hiding the others.
- gh runs with prompts disabled and a timeout. Without a terminal the script behaves like `--check` unless `--yes` is given.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | No open PRs, or everything approved was merged |
| 1 | `--check`/`--json` found open PRs, a merge failed, or a `--merge` PR was skipped |
| 2 | `--check`/`--json` could not inspect a repo, or git/gh is missing or not logged in |
| 130 | Interrupted with Ctrl-C |

### Claude skill

`skills/review-prs/SKILL.md` builds on the tool: Claude runs `--json`, reads each PR's diff and release notes, writes a short risk summary next to the tool's verdict, asks which PRs to merge, and merges only those with `--merge`. Ask Claude Code to "review the open PRs" from `C:\Repos` or any repo. It is part of the `koysor-skills` plugin below.

## Machine setup: install-workspace

Run once on each machine after cloning, and again whenever you like; it only changes what is missing or out of date. It does three things:

1. Copies `workspace/CLAUDE.md` (the Claude Code guidance for the folder that holds all the sibling repos: layout, shared conventions, cross-repo commands) into that parent folder, backing up a differing copy to `CLAUDE.md.bak`. If that folder has a `CLAUDE.private.md`, it is appended to the copy. That file is for guidance about private repos: it is in no git repo, so it is set up by hand on each machine. A change to it makes the copy out of date, like a change to `workspace/CLAUDE.md`.
2. Makes sure the `koysor-skills` plugin below is installed at user scope: adds the `repo-tools` marketplace (`koysor/repo-tools` on GitHub) and installs the plugin if either is missing. A disabled plugin is reported, not re-enabled. Skipped if `claude` is not on PATH.
3. Compares the installed plugin version with `.claude-plugin/plugin.json` in this checkout. `--check` fails if the installed one is older; a plain run only prints a hint. `--update` lists the plugins again after updating, prints the old and new version, and fails if the installed one is still older, which usually means a version bump has not been pushed to `koysor/repo-tools` yet. An installed version newer than the checkout just suggests pulling repo-tools.

```bash
uv run install-workspace             # set up anything missing
uv run install-workspace --update    # same, then update the marketplace and plugin to the latest push
uv run install-workspace --check     # report only; exit 1 if anything is missing or out of date
uv run install-workspace --no-plugin # only the CLAUDE.md copy
uv run install-workspace --root PATH
```

Exit codes: 0 set up, 1 `--check` found something missing or out of date, or the plugin is still older than this checkout after an install or `--update`, 2 a `claude` command failed, the plugin is not listed after installing or updating it, or `--root` is not a folder. `sync-check` runs it with `--update`.

Edit `workspace/CLAUDE.md` here, commit it and re-run the command; never edit the copy. It is a copy rather than an `@repo-tools/workspace/CLAUDE.md` import because Claude Code asks for approval of an import from outside the project once in every repo, and ignores it until then.

## Shared Claude Code skills (`koysor-skills` plugin)

This repo is also a Claude Code plugin marketplace. Skills in `skills/` are shared by every repo once the plugin is installed at user scope; skills that only make sense in one repo stay in that repo's `.claude/skills/`.

| Skill | What it does |
|---|---|
| `koysor-skills:review-prs` | Reviews and merges open PRs across the sibling repos with `review-prs` |
| `koysor-skills:marimo-helper` | Rules for marimo notebooks: unique globals, reactive dependencies, browser limits |
| `koysor-skills:generate-card` | Writes a new card with its edges and links, and checks it |
| `koysor-skills:generate-edges` | Adds concept links for a card that has few or none |
| `koysor-skills:add-resources` | Adds website and video links to cards that have none |
| `koysor-skills:validate-card` | Checks a card against the structure and authoring rules |
| `koysor-skills:bulk-validate` | The same across a topic or the whole site |
| `koysor-skills:validate-links` | Checks every link in `resources.json` |
| `koysor-skills:review-card` | Reviews a card's content quality |
| `koysor-skills:review-edges` | Audits `edges.json` |
| `koysor-skills:find-duplicates` | Finds cards whose concepts overlap |
| `koysor-skills:gap-analysis` | Finds poorly connected cards and missing concepts |
| `koysor-skills:update-docs` | Updates the counts in the site's `README.md` |

`install-workspace` installs it (see above). To do it by hand instead:

```bash
claude plugin marketplace add koysor/repo-tools
claude plugin install koysor-skills@repo-tools --scope user
```

The flash card skills (`generate-card` to `update-docs`) work on any site built with [flash-cards](https://github.com/koysor/flash-cards). They take topics and headings from the site's `site.toml`, and its audience, language and sources from its `AUTHORING.md`, so they hold nothing about a particular site.

To change a skill, edit it in `skills/`, bump `version` in `.claude-plugin/plugin.json`, commit and push, then pick it up on each machine with `uv run install-workspace --update` (or `sync-check`), which runs `claude plugin marketplace update repo-tools` and `claude plugin update koysor-skills@repo-tools`. CI fails a pull request that changes `skills/` or `agents/` without that bump (`check_plugin_version.py`), and validates the manifests.

## Development

Source lives under `src/repo_tools/`: shared helpers in `cli.py`, `git.py`, `gh.py`, `pyproject.py`, and `workspace.py`, and one module per CLI entrypoint (`check_all.py`, `check_conventions.py`, `check_leaks.py`, `clone_repos.py`, `doctor.py`, `install_workspace.py`, `repo_status.py`, `review_prs.py`, `sync_check.py`, `sync_repos.py`).

This repo is public. Never name, describe or reference a private sibling repo in anything committed here: code, tests, docs, examples and sample output, commit messages, and pull request titles and descriptions. Use public repos or made-up names (`app`, `lib`, `notes`) instead. Guidance about private repos belongs in those repos or in `CLAUDE.private.md` in the repos folder. `gh repo list koysor --json name,visibility` shows which repos are private.

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run ty check
claude plugin validate .                            # plugin and marketplace manifests
uvx --from shellcheck-py shellcheck sync-check.sh
```

The tests build throwaway local bare remotes and clones, and fake `gh` and `claude` with callables, so they need no network, GitHub login or Claude Code install.

`.gitattributes` keeps `.ps1`/`.cmd` files CRLF and `.sh` files LF. `sync-check.sh` is committed executable; when adding a shell script on Windows, set the bit with `git update-index --chmod=+x <file>`.
