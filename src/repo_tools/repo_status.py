"""Show detailed git status for sibling git repos, without changing any of them.

Scans the parent directory of this repo (or --root) for git repos and reports,
for each one, the branch, how far it is ahead of or behind its upstream, the
staged, unstaged, untracked and conflicted files, stashes, any operation left
half-finished, and the last commit.  With --ci it also shows the latest GitHub
Actions run of each workflow on each repo's branch, using the `gh` CLI.

Needs git >= 2.21 (`%as` date format); --ci needs `gh`, logged in.
"""

import argparse
import json
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .cli import (
    BOLD,
    GREEN,
    RED,
    YELLOW,
    Painter,
    add_root_argument,
    configure_utf8_stdio,
    make_painter,
    non_negative_int,
    should_color,
)
from .gh import GhError, GhRunner, gh_json, repo_slug, run_gh
from .git import (
    FIELD_SEP,
    Commit,
    RepoError,
    discover_repos,
    fetch_prune,
    git_out,
    in_progress_operation,
    run_git,
    select_repos,
)

DEFAULT_MAX_FILES = 10
CI_RUN_LIMIT = 50  # recent runs scanned for the latest one of each workflow
CI_FIELDS = "workflowName,status,conclusion,headSha,url,createdAt,event"

PASSING_CONCLUSIONS = ("success", "skipped", "neutral")


@dataclass(frozen=True, slots=True)
class WorkflowRun:
    """Summary of a single GitHub Actions workflow run."""

    workflow: str
    status: str  # queued, in_progress, completed, ...
    conclusion: str  # success, failure, cancelled, ... ("" until completed)
    sha: str
    url: str

    @classmethod
    def from_gh(cls, data: dict[str, Any]) -> WorkflowRun:
        """Build a `WorkflowRun` from a `gh run list --json` object."""
        return cls(
            workflow=data.get("workflowName") or "unnamed workflow",
            status=(data.get("status") or "").lower(),
            conclusion=(data.get("conclusion") or "").lower(),
            sha=data.get("headSha") or "",
            url=data.get("url") or "",
        )

    @property
    def outcome(self) -> str:
        """passing, failing, running or cancelled."""
        if self.status != "completed":
            return "running"
        if self.conclusion in PASSING_CONCLUSIONS:
            return "passing"
        if self.conclusion == "cancelled":
            return "cancelled"
        return "failing"  # failure, timed_out, startup_failure, action_required, ...


@dataclass(slots=True)
class CiStatus:
    """Latest run per GitHub Actions workflow for one repository branch."""

    runs: list[WorkflowRun] = field(default_factory=list)  # latest per workflow

    @property
    def outcome(self) -> str:
        """The worst outcome across workflows, or "no runs"."""
        outcomes = {run.outcome for run in self.runs}
        for outcome in ("failing", "running", "cancelled", "passing"):
            if outcome in outcomes:
                return outcome
        return "no runs"


def latest_per_workflow(data: list[dict[str, Any]]) -> list[WorkflowRun]:
    """The newest run of each workflow; gh lists runs newest first."""
    latest: dict[str, WorkflowRun] = {}
    for item in data:
        run = WorkflowRun.from_gh(item)
        latest.setdefault(run.workflow, run)
    return sorted(latest.values(), key=lambda run: run.workflow.lower())


def ci_status(path: Path, branch: str, gh: GhRunner) -> CiStatus:
    """Latest run of each workflow on `branch` of `path`'s GitHub repo.

    Raises RepoError (no GitHub origin) or GhError (gh failed).
    """
    data = gh_json(
        gh,
        [
            "run",
            "list",
            "-R",
            repo_slug(path),
            "--branch",
            branch,
            "--limit",
            str(CI_RUN_LIMIT),
            "--json",
            CI_FIELDS,
        ],
    )
    if not isinstance(data, list):
        raise GhError("gh run list did not return a list")
    return CiStatus(latest_per_workflow(data))


@dataclass(slots=True)
class RepoStatus:
    """Git working-tree, branch/upstream, and optional CI state for one repo."""

    path: Path
    branch: str | None = None  # None means detached HEAD
    upstream: str | None = None
    upstream_gone: bool = False  # configured, but deleted on the remote
    ahead: int = 0
    behind: int = 0
    staged: list[str] = field(default_factory=list)  # "M  path" style entries
    unstaged: list[str] = field(default_factory=list)
    untracked: list[str] = field(default_factory=list)
    conflicted: list[str] = field(default_factory=list)
    diffstat: str = ""
    stashes: int = 0
    operation: str | None = None  # a rebase/merge/... already in progress
    last_commit: Commit | None = None  # None for a repo with no commits yet
    fetch_error: str | None = None
    error: str | None = None  # a git command failed; state is unreliable
    upstream_sha: str | None = None  # the commit CI should have run on
    ci: CiStatus | None = None  # None when CI was not asked for or not checked
    ci_note: str | None = None  # why CI was not checked, when that is expected
    ci_error: str | None = None  # gh failed, so the CI state is unknown

    @property
    def name(self) -> str:
        """Directory name of the repository."""
        return self.path.name

    @property
    def dirty(self) -> bool:
        """Whether there are staged, unstaged, untracked, or conflicted files."""
        return bool(self.staged or self.unstaged or self.untracked or self.conflicted)

    @property
    def clean(self) -> bool:
        """Nothing to commit, push, pull, or finish.  Stashes are informational."""
        return not (self.dirty or self.ahead or self.behind or self.operation)

    @property
    def problem(self) -> str | None:
        """Why this report may be wrong or missing, if it may be."""
        if self.error:
            return self.error
        if self.fetch_error:
            return f"fetch failed: {self.fetch_error}"
        if self.ci_error:
            return f"CI status unknown: {self.ci_error}"
        return None

    @property
    def ci_failing(self) -> bool:
        """Whether CI was checked and at least one workflow is failing."""
        return self.ci is not None and self.ci.outcome == "failing"


def _parse_header(status: RepoStatus, header: str) -> None:
    """Apply one `# branch.*` line of `git status --porcelain=v2 --branch`."""
    key, _, value = header.partition(" ")
    match key:
        case "branch.head":
            status.branch = None if value == "(detached)" else value
        case "branch.upstream":
            # git omits branch.ab when the upstream branch no longer exists.
            status.upstream, status.upstream_gone = value, True
        case "branch.ab":
            ahead, behind = value.split()  # e.g. "+2 -1"
            status.ahead, status.behind = abs(int(ahead)), abs(int(behind))
            status.upstream_gone = False


def _add_entry(status: RepoStatus, xy: str, path: str) -> None:
    """File a changed path under staged and/or unstaged; '.' means unchanged."""
    staged, unstaged = xy
    if staged != ".":
        status.staged.append(f"{staged}  {path}")
    if unstaged != ".":
        status.unstaged.append(f"{unstaged}  {path}")


def parse_porcelain(status: RepoStatus, output: str) -> None:
    """Fill `status` from `git status --porcelain=v2 --branch -z` output.

    Raises ValueError for output that does not look like porcelain v2, so a
    git change cannot silently produce an all-clear.
    """
    records = iter(output.split("\0"))
    for record in records:
        kind, _, rest = record.partition(" ")
        match kind:
            case "#":
                _parse_header(status, rest)
            case "1":  # XY sub mH mI mW hH hI path
                _add_entry(status, rest[:2], rest.split(" ", 7)[-1])
            case "2":  # XY sub mH mI mW hH hI Xscore path, then the original path
                path = rest.split(" ", 8)[-1]
                original = next(records, None)
                if not original:
                    raise ValueError(f"truncated rename record for {path!r}")
                _add_entry(status, rest[:2], f"{original} -> {path}")
            case "u":  # XY sub m1 m2 m3 mW h1 h2 h3 path
                status.conflicted.append(rest.split(" ", 9)[-1])
            case "?":
                status.untracked.append(rest)
            case "" | "!":  # trailing NUL, or an ignored file
                pass
            case _:
                raise ValueError(f"unexpected status record: {record!r}")


def _inspect_ci(status: RepoStatus, gh: GhRunner) -> None:
    """Populate `ci`, `ci_note`, or `ci_error` on `status` when possible."""
    if status.branch is None:
        status.ci_note = "detached HEAD"
        return
    if status.upstream and not status.upstream_gone:
        done = run_git(status.path, "rev-parse", "@{upstream}")
        if done.returncode == 0:
            status.upstream_sha = done.stdout.strip()
    # Runs are listed for the upstream branch name when it differs locally.
    branch = status.branch
    if status.upstream and "/" in status.upstream:
        branch = status.upstream.split("/", 1)[1]
    try:
        status.ci = ci_status(status.path, branch, gh)
    except RepoError as exc:  # no origin, or not on GitHub: nothing to check
        status.ci_note = str(exc)
    except (GhError, KeyError, TypeError, ValueError) as exc:
        status.ci_error = str(exc)


def _inspect(status: RepoStatus, fetch: bool) -> None:
    """Populate git branch, file, stash, operation, and commit fields on `status`."""
    path = status.path
    if fetch:
        status.fetch_error = fetch_prune(path)

    # -z so paths with spaces or odd characters arrive unquoted.
    parse_porcelain(status, git_out(path, "status", "--porcelain=v2", "--branch", "-z"))
    status.operation = in_progress_operation(path)
    status.stashes = len(git_out(path, "stash", "list").splitlines())

    # A repo with no commits yet makes `git log` fail; that is not an error.
    log = run_git(
        path, "log", "-1", f"--format=%h{FIELD_SEP}%as{FIELD_SEP}%an{FIELD_SEP}%s"
    )
    if log.returncode == 0 and log.stdout.strip():
        status.last_commit = Commit.parse(log.stdout.strip())

    if status.staged or status.unstaged:
        diff_args = (
            ["diff", "--shortstat", "HEAD"]
            if status.last_commit is not None
            else ["diff", "--cached", "--shortstat"]
        )
        diff = run_git(path, *diff_args)
        if diff.returncode == 0:
            status.diffstat = diff.stdout.strip()


def inspect_repo(
    path: Path, fetch: bool = False, gh: GhRunner | None = None
) -> RepoStatus:
    """Describe the state of `path`, and its CI runs when `gh` is given.

    Never raises for a misbehaving repo: the failure is recorded on the status
    so one bad repo cannot hide the report for the others.
    """
    status = RepoStatus(path=path)
    try:
        _inspect(status, fetch)
    except (OSError, subprocess.SubprocessError, RepoError, ValueError) as exc:
        status.error = str(exc)
        return status
    if gh is not None:
        _inspect_ci(status, gh)
    return status


def _relation(status: RepoStatus) -> str:
    """Say how the branch compares with its upstream, in a few words."""
    if status.upstream is None:
        return "no upstream"
    if status.upstream_gone:
        return f"{status.upstream} (gone)"
    parts = [
        f"{label} {count}"
        for label, count in (("ahead", status.ahead), ("behind", status.behind))
        if count
    ]
    if not parts:
        return f"in sync with {status.upstream}"
    return f"{', '.join(parts)} of {status.upstream}"


def _clean_label(status: RepoStatus) -> str:
    """Name a clean repo, noting what "clean" cannot vouch for."""
    notes = []
    if status.branch is None:
        notes.append("detached HEAD")
    elif status.upstream is None:
        notes.append("no upstream")
    elif status.upstream_gone:
        notes.append("upstream gone")
    if status.stashes:
        notes.append(f"{status.stashes} stashed")
    return f"{status.name} ({', '.join(notes)})" if notes else status.name


def _section(title: str, entries: list[str], max_files: int) -> list[str]:
    """List `entries` under `title`, capped at `max_files` (0 means no cap)."""
    if not entries:
        return []
    shown = entries[:max_files] if max_files else entries
    lines = [f"  {title} ({len(entries)}):"]
    lines.extend(f"    {entry}" for entry in shown)
    if len(shown) < len(entries):
        lines.append(f"    ... {len(entries) - len(shown)} more")
    return lines


def _render_repo(status: RepoStatus, max_files: int, paint: Painter) -> list[str]:
    """Render status lines for one dirty, ahead/behind, or mid-operation repo."""
    branch = status.branch or "detached HEAD"
    lines = [paint(f"{status.name}  [{branch}]  {_relation(status)}", BOLD)]
    if status.operation:
        lines.append(paint(f"  {status.operation} in progress", YELLOW))
    lines += _section("conflicted", status.conflicted, max_files)
    lines += _section("staged", status.staged, max_files)
    lines += _section("unstaged", status.unstaged, max_files)
    lines += _section("untracked", status.untracked, max_files)
    if status.diffstat:
        lines.append(f"  diffstat: {status.diffstat}")
    if status.stashes:
        lines.append(f"  stashes: {status.stashes}")
    if commit := status.last_commit:
        lines.append(
            f"  last commit: {commit.sha}  {commit.date}  "
            f"{commit.author}: {commit.subject}"
        )
    return [*lines, ""]


OUTCOME_COLORS = {
    "failing": RED,
    "running": YELLOW,
    "cancelled": YELLOW,
    "passing": GREEN,
}


def _render_ci(statuses: list[RepoStatus], paint: Painter) -> list[str]:
    """One line per repo with its overall CI outcome; failures get their URLs."""
    checked = [s for s in statuses if s.ci is not None or s.ci_note]
    if not checked:
        return []
    width = max(len(s.name) for s in checked)
    lines = [paint("CI (latest run of each workflow):", BOLD)]
    for status in checked:
        name = status.name.ljust(width)
        if status.ci is None:
            lines.append(f"  {name}  not checked: {status.ci_note}")
            continue
        outcome = status.ci.outcome
        by_outcome: dict[str, list[str]] = {}
        for run in status.ci.runs:
            by_outcome.setdefault(run.outcome, []).append(run.workflow)
        detail = "; ".join(
            f"{label} {', '.join(names)}"
            for label, names in by_outcome.items()
            if label != "passing"
        )
        if outcome == "passing":
            count = len(status.ci.runs)
            detail = f"{count} workflow" if count == 1 else f"{count} workflows"
        # Path filters mean not every workflow runs on every commit, so only
        # flag the case where nothing at all has run on the pushed commit.
        not_run_on_head = bool(
            status.upstream_sha
            and status.ci.runs
            and all(r.sha != status.upstream_sha for r in status.ci.runs)
        )
        line = f"  {name}  {paint(outcome, OUTCOME_COLORS.get(outcome, BOLD))}"
        if outcome != "no runs":
            line += f"  {detail}"
        if not_run_on_head and status.upstream_sha:
            line += f"  (nothing has run on {status.upstream_sha[:7]} yet)"
        lines.append(line)
        lines.extend(
            f"    {run.workflow}: {run.conclusion or run.status}  {run.url}"
            for run in status.ci.runs
            if run.outcome == "failing"
        )
    return [*lines, ""]


def render_json(statuses: list[RepoStatus], *, dirty_only: bool = False) -> str:
    """Machine-readable status report for scripting."""
    selected = [s for s in statuses if s.dirty or s.problem] if dirty_only else statuses
    payload = []
    for s in selected:
        ci_payload: dict[str, Any] | None = None
        if s.ci is not None:
            ci_payload = {
                "outcome": s.ci.outcome,
                "runs": [
                    {
                        "workflow": r.workflow,
                        "status": r.status,
                        "conclusion": r.conclusion,
                        "outcome": r.outcome,
                        "sha": r.sha,
                        "url": r.url,
                    }
                    for r in s.ci.runs
                ],
            }
        payload.append(
            {
                "name": s.name,
                "path": str(s.path),
                "branch": s.branch,
                "upstream": s.upstream,
                "upstream_gone": s.upstream_gone,
                "ahead": s.ahead,
                "behind": s.behind,
                "dirty": s.dirty,
                "clean": s.clean,
                "staged": s.staged,
                "unstaged": s.unstaged,
                "untracked": s.untracked,
                "conflicted": s.conflicted,
                "diffstat": s.diffstat,
                "stashes": s.stashes,
                "operation": s.operation,
                "last_commit": asdict(s.last_commit) if s.last_commit else None,
                "upstream_sha": s.upstream_sha,
                "ci": ci_payload,
                "ci_note": s.ci_note,
                "problem": s.problem,
            }
        )
    return json.dumps({"repos": payload}, indent=2) + "\n"


def render_report(
    statuses: list[RepoStatus],
    color: bool = False,
    max_files: int = DEFAULT_MAX_FILES,
    *,
    dirty_only: bool = False,
) -> str:
    """Describe every repo with something to do, CI, problems, then clean repos."""
    paint = make_painter(color)

    lines: list[str] = []
    for status in statuses:
        if dirty_only:
            if not status.error and status.dirty:
                lines += _render_repo(status, max_files, paint)
        elif not status.error and not status.clean:
            lines += _render_repo(status, max_files, paint)

    if not dirty_only:
        lines += _render_ci(statuses, paint)

    problems = [(s, s.problem) for s in statuses if s.problem]
    if problems:
        lines.append(paint("Needs attention:", YELLOW))
        lines.extend(f"  {s.name}: {reason}" for s, reason in problems)
        lines.append("")

    if dirty_only:
        if not lines:
            return "No dirty repos.\n"
        return "\n".join(lines).rstrip() + "\n"

    clean = [_clean_label(s) for s in statuses if s.clean and not s.problem]
    if clean:
        lines.append(f"Clean: {', '.join(clean)}")
    return "\n".join(lines).rstrip() + "\n"


def status_all(
    root: Path,
    *,
    names: Sequence[str] = (),
    dirty_only: bool = False,
    as_json: bool = False,
    fetch: bool = False,
    color: bool = False,
    max_files: int = DEFAULT_MAX_FILES,
    gh: GhRunner | None = None,
    out: Callable[[str], None] = lambda text: print(text, end=""),
) -> int:
    """Run the whole report; returns the process exit code.

    With `gh`, CI runs are checked too and a failing workflow makes the exit
    code 1, like uncommitted work does.
    """
    repos = select_repos(root, names, discover=discover_repos)
    if not repos:
        out(
            json.dumps({"repos": []}) + "\n"
            if as_json
            else f"No git repos found in {root}\n"
        )
        return 0

    with ThreadPoolExecutor(max_workers=min(8, len(repos))) as pool:
        statuses = list(pool.map(lambda p: inspect_repo(p, fetch, gh), repos))

    out(
        render_json(statuses, dirty_only=dirty_only)
        if as_json
        else render_report(statuses, color, max_files, dirty_only=dirty_only)
    )
    if any(s.problem for s in statuses):
        return 2
    if dirty_only:
        return 1 if any(s.dirty for s in statuses) else 0
    if any(s.ci_failing for s in statuses):
        return 1
    return 0 if all(s.clean for s in statuses) else 1


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `repo-status`."""
    parser = argparse.ArgumentParser(
        description="Show detailed git status for sibling git repos."
    )
    add_root_argument(parser)
    parser.add_argument(
        "--repo",
        action="append",
        default=[],
        metavar="NAME",
        help="check only this repo; repeat for more (default: every repo)",
    )
    parser.add_argument(
        "--dirty",
        action="store_true",
        help="show only repos with uncommitted changes (exit 1 if any are dirty)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the status report as JSON",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="fetch each repo first so ahead/behind is current "
        "(default: use the last fetch)",
    )
    parser.add_argument(
        "--max-files",
        type=non_negative_int,
        default=DEFAULT_MAX_FILES,
        help="files listed per category per repo, 0 for all "
        f"(default: {DEFAULT_MAX_FILES})",
    )
    parser.add_argument(
        "--ci",
        action="store_true",
        help="also show the latest GitHub Actions run of each workflow on each "
        "repo's branch (needs gh, logged in); a failing workflow makes the exit code 1",
    )
    args = parser.parse_args(argv)

    for tool in ("git", *(["gh"] if args.ci else [])):
        if shutil.which(tool) is None:
            print(f"repo-status: {tool} was not found on PATH", file=sys.stderr)
            return 2

    configure_utf8_stdio()
    try:
        return status_all(
            args.root,
            names=args.repo,
            dirty_only=args.dirty,
            as_json=args.json,
            fetch=args.fetch,
            color=should_color(as_json=args.json),
            max_files=args.max_files,
            gh=run_gh if args.ci else None,
        )
    except LookupError as exc:
        print(f"repo-status: {exc.args[0]}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
