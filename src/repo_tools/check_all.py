"""Run lint, format, type checks and tests in every sibling repo; print one table.

Scans the parent directory of this repo (or --root) for git repos with a
`pyproject.toml`.  In each one it runs `uv sync --locked`, then these steps
under `uv run --no-sync`, picking each command from the repo's dependencies:

    lint    ruff check .            (if ruff is a dependency)
    format  ruff format --check .   (if ruff is a dependency)
    types   ty check                (if ty is a dependency)
            mypy src | mypy .       (else if mypy is; bare `mypy` when
                                     [tool.mypy] sets `files`)
    tests   pytest                  (if pytest is a dependency and the repo
                                     has tests/ or [tool.pytest] testpaths)

A repo can override or switch off any step in its pyproject.toml:

    [tool.repo-tools.check-all]
    lint = ["ruff", "check", "src", "tests"]
    types = false

A command whose first word is a Python tool in MODULE_TOOLS (ruff, pytest,
black and so on) runs as `python -m <tool> ...`, through the repo's own
interpreter.  That skips the tool's .exe launcher in .venv/Scripts, which
Windows Application Control can block.  Any other command runs as written.

Nothing is fixed or committed.  `uv sync --locked` does bring each repo's
.venv in line with its lock file, as `uv run` would.
"""

import argparse
import enum
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .cli import (
    BOLD,
    GREEN,
    RED,
    add_root_argument,
    configure_utf8_stdio,
    make_painter,
    non_negative_int,
    positive_int,
    should_color,
)
from .git import run_git, select_repos
from .pyproject import child_env, dependency_names, read_pyproject

STEPS = ("lint", "format", "types", "tests")
DEFAULT_TIMEOUT = 900
DEFAULT_TAIL = 20
DEFAULT_JOBS = 4
PYTEST_NO_TESTS = 5

# Tools that can be run as `python -m <name>`.  Running them that way avoids
# their console-script launchers (pytest.exe and so on), which Windows
# Application Control can refuse to start.
MODULE_TOOLS = frozenset(
    {"black", "flake8", "isort", "mypy", "pylint", "pytest", "ruff", "ty"}
)

Runner = Callable[[Path, Sequence[str], float], subprocess.CompletedProcess[str]]


class Status(enum.StrEnum):
    """Outcome status for a single check-all step."""

    PASS = "pass"
    FAIL = "FAIL"
    SKIP = "-"  # not applicable to this repo, or switched off
    NOT_RUN = "not run"  # an earlier step (uv sync) failed
    ERROR = "ERROR"  # could not be run: timeout, uv missing, bad config


@dataclass(slots=True)
class StepResult:
    """Result of executing (or skipping) one step in a repo."""

    step: str
    status: Status
    command: list[str] = field(default_factory=list)
    detail: str = ""  # why it was skipped, or why it errored
    output: str = ""
    seconds: float = 0.0


@dataclass(slots=True)
class RepoResult:
    """Aggregated step results and runtime for a single sibling repo."""

    path: Path
    results: list[StepResult] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def name(self) -> str:
        """Directory name of the repository."""
        return self.path.name

    def get(self, step: str) -> StepResult | None:
        """Return the result for `step`, or None if it was not run."""
        return next((r for r in self.results if r.step == step), None)

    @property
    def failed(self) -> bool:
        """Whether any step exited with a non-zero test/check failure."""
        return any(r.status is Status.FAIL for r in self.results)

    @property
    def errored(self) -> bool:
        """Whether any step could not be executed (timeout, missing tool, bad config)."""
        return any(r.status is Status.ERROR for r in self.results)


def _has_tests(path: Path, pyproject: dict[str, Any]) -> bool:
    """Return True if the repo has a `tests/` directory or pytest `testpaths`."""
    pytest_config = pyproject.get("tool", {}).get("pytest", {}).get("ini_options", {})
    return bool(pytest_config.get("testpaths")) or (path / "tests").is_dir()


def default_command(
    step: str, path: Path, pyproject: dict[str, Any]
) -> list[str] | str:
    """The command for `step`, or the reason it does not apply to this repo."""
    deps = dependency_names(pyproject)
    match step:
        case "lint":
            return (
                ["ruff", "check", "."] if "ruff" in deps else "ruff is not a dependency"
            )
        case "format":
            if "ruff" not in deps:
                return "ruff is not a dependency"
            return ["ruff", "format", "--check", "."]
        case "types":
            if "ty" in deps:
                return ["ty", "check"]
            if "mypy" in deps:
                if pyproject.get("tool", {}).get("mypy", {}).get("files"):
                    return ["mypy"]
                return ["mypy", "src" if (path / "src").is_dir() else "."]
            return "no type checker (ty or mypy) is a dependency"
        case "tests":
            if "pytest" not in deps:
                return "pytest is not a dependency"
            if not _has_tests(path, pyproject):
                return "no tests/ directory or testpaths"
            return ["pytest"]
    raise ValueError(f"unknown step {step!r}")


def plan(path: Path, pyproject: dict[str, Any], step: str) -> list[str] | str:
    """Command for `step` after any [tool.repo-tools.check-all] override.

    Returns a reason string when the step is skipped.  Raises ValueError for an
    override that is neither false nor a non-empty list of strings.
    """
    overrides = pyproject.get("tool", {}).get("repo-tools", {}).get("check-all", {})
    if step not in overrides:
        return default_command(step, path, pyproject)
    value = overrides[step]
    if value is False:
        return "switched off in [tool.repo-tools.check-all]"
    if (
        isinstance(value, list)
        and value
        and all(isinstance(part, str) and part for part in value)
    ):
        return list(value)
    raise ValueError(
        f"[tool.repo-tools.check-all] {step} must be false or a list of strings"
    )


def as_module(command: Sequence[str]) -> list[str]:
    """`command` rewritten as `python -m <tool> ...` when its tool allows it."""
    if command and command[0] in MODULE_TOOLS:
        return ["python", "-m", *command]
    return list(command)


def run_uv(
    path: Path, args: Sequence[str], timeout: float
) -> subprocess.CompletedProcess[str]:
    """Run uv in `path` with no way to prompt, capturing stdout and stderr together."""
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["uv", *args],  # noqa: S607 - uv is looked up on PATH on purpose
        cwd=path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        timeout=timeout,
        env=child_env(),
    )


def _execute(
    step: str, uv_args: list[str], path: Path, run: Runner, timeout: float
) -> StepResult:
    """Run one `uv` command and map exit codes/exceptions into a `StepResult`."""
    start = time.monotonic()
    result = StepResult(step, Status.PASS, command=["uv", *uv_args])
    try:
        done = run(path, uv_args, timeout)
    except subprocess.TimeoutExpired as exc:
        result.status, result.detail = Status.ERROR, f"timed out after {timeout:g}s"
        partial = exc.stdout or b""
        result.output = (
            partial.decode("utf-8", "replace")
            if isinstance(partial, bytes)
            else partial
        )
    except OSError as exc:
        result.status, result.detail = Status.ERROR, str(exc)
    else:
        result.output = done.stdout or ""
        if step == "tests" and done.returncode == PYTEST_NO_TESTS:
            result.status, result.detail = Status.SKIP, "pytest collected no tests"
        elif done.returncode != 0:
            result.status, result.detail = Status.FAIL, f"exit status {done.returncode}"
    result.seconds = time.monotonic() - start
    return result


def check_repo(
    path: Path,
    steps: Sequence[str] = STEPS,
    run: Runner = run_uv,
    timeout: float = DEFAULT_TIMEOUT,
    *,
    no_sync: bool = False,
) -> RepoResult:
    """Sync `path`, then run each step.  Never raises for a misbehaving repo."""
    start = time.monotonic()
    repo = RepoResult(path)
    try:
        pyproject = read_pyproject(path)
        if pyproject is None:
            raise ValueError("missing pyproject.toml")
    except ValueError as exc:
        repo.results.append(StepResult("sync", Status.ERROR, detail=str(exc)))
        repo.results += [StepResult(s, Status.NOT_RUN) for s in steps]
        return repo

    if no_sync:
        sync = StepResult("sync", Status.SKIP, detail="skipped (--no-sync)")
        sync_ok = True
    else:
        sync = _execute("sync", ["sync", "--locked"], path, run, timeout)
        sync_ok = sync.status is Status.PASS
    repo.results.append(sync)
    for step in steps:
        if not sync_ok:
            repo.results.append(
                StepResult(step, Status.NOT_RUN, detail="uv sync failed")
            )
            continue
        try:
            command = plan(path, pyproject, step)
        except ValueError as exc:
            repo.results.append(StepResult(step, Status.ERROR, detail=str(exc)))
            continue
        if isinstance(command, str):
            repo.results.append(StepResult(step, Status.SKIP, detail=command))
            continue
        repo.results.append(
            _execute(
                step, ["run", "--no-sync", *as_module(command)], path, run, timeout
            )
        )
    repo.seconds = time.monotonic() - start
    return repo


def has_local_changes(path: Path) -> bool:
    """Whether `path` has uncommitted edits/untracked files or unpushed commits."""
    status = run_git(path, "status", "--porcelain")
    if status.returncode != 0 or status.stdout.strip():
        return True
    upstream = run_git(path, "rev-parse", "--verify", "-q", "@{u}")
    if upstream.returncode == 0:
        ahead = run_git(path, "rev-list", "--count", "@{u}..HEAD")
        if ahead.returncode != 0:
            return True
        return int(ahead.stdout.strip() or "0") > 0
    return run_git(path, "rev-parse", "--verify", "-q", "HEAD").returncode == 0


def python_repos(root: Path, names: Sequence[str] = ()) -> tuple[list[Path], list[str]]:
    """Repos with a pyproject.toml, and the names of those without one.

    Raises LookupError when `names` asks for a repo that is not in `root`.
    """
    repos = select_repos(root, names)
    with_project = [p for p in repos if (p / "pyproject.toml").is_file()]
    without = [p.name for p in repos if not (p / "pyproject.toml").is_file()]
    return with_project, without


def _tail(text: str, lines: int) -> list[str]:
    """Return the last `lines` lines of `text`, or all lines when `lines == 0`."""
    body = text.rstrip().splitlines()
    return body[-lines:] if lines else body


def render_report(
    repos: list[RepoResult],
    steps: Sequence[str] = STEPS,
    without_project: Sequence[str] = (),
    color: bool = False,
    tail: int = DEFAULT_TAIL,
) -> str:
    """One row per repo, then the output of every failed or errored step."""
    columns = ["sync", *steps]
    paint_for = {Status.PASS: GREEN, Status.FAIL: RED, Status.ERROR: RED}
    paint = make_painter(color)

    name_width = max([len("repo"), *(len(r.name) for r in repos)])
    widths = [max(len(c), len(Status.NOT_RUN)) for c in columns]
    header = "  ".join(
        [
            "repo".ljust(name_width),
            *(c.ljust(w) for c, w in zip(columns, widths, strict=True)),
            "time",
        ]
    )
    lines = [paint(header, BOLD)]
    for repo in repos:
        cells = [repo.name.ljust(name_width)]
        for column, width in zip(columns, widths, strict=True):
            result = repo.get(column)
            status = result.status if result else Status.SKIP
            cells.append(paint(str(status).ljust(width), paint_for.get(status)))
        cells.append(f"{repo.seconds:.0f}s")
        lines.append("  ".join(cells).rstrip())

    problems = [
        (repo, r)
        for repo in repos
        for r in repo.results
        if r.status in (Status.FAIL, Status.ERROR)
    ]
    for repo, result in problems:
        title = f"{repo.name} {result.step}: {result.status} ({result.detail})"
        lines += ["", paint(title, RED if color else None)]
        if result.command:
            lines.append(f"  $ {' '.join(result.command)}")
        lines += [f"  {line}" for line in _tail(result.output, tail)]

    skipped = [
        f"{repo.name} {r.step}: {r.detail}"
        for repo in repos
        for r in repo.results
        if r.status is Status.SKIP and r.detail
    ]
    if skipped:
        lines += ["", "Skipped:", *(f"  {s}" for s in skipped)]
    if without_project:
        lines += ["", f"No pyproject.toml: {', '.join(without_project)}"]
    return "\n".join(lines) + "\n"


def render_json(
    repos: list[RepoResult],
    without_project: Sequence[str] = (),
) -> str:
    """Machine-readable check results for scripting."""
    payload = [
        {
            "name": repo.name,
            "path": str(repo.path),
            "seconds": round(repo.seconds, 3),
            "passed": not (repo.failed or repo.errored),
            "steps": {
                r.step: {
                    "status": str(r.status),
                    "detail": r.detail,
                    "command": r.command,
                    "seconds": round(r.seconds, 3),
                    "output": r.output,
                }
                for r in repo.results
            },
        }
        for repo in repos
    ]
    return (
        json.dumps(
            {"repos": payload, "without_project": list(without_project)}, indent=2
        )
        + "\n"
    )


def check_all(
    root: Path,
    *,
    names: Sequence[str] = (),
    steps: Sequence[str] = STEPS,
    jobs: int = DEFAULT_JOBS,
    timeout: float = DEFAULT_TIMEOUT,
    tail: int = DEFAULT_TAIL,
    dirty_only: bool = False,
    no_sync: bool = False,
    as_json: bool = False,
    color: bool = False,
    run: Runner = run_uv,
    out: Callable[[str], None] = lambda text: print(text, end=""),
    progress: Callable[[str], None] | None = None,
) -> int:
    """Check every repo and print the report; returns the process exit code."""
    repos, without = python_repos(root, names)
    if dirty_only:
        repos = [p for p in repos if has_local_changes(p)]
    if not repos:
        if as_json:
            out(json.dumps({"repos": [], "without_project": without}, indent=2) + "\n")
        else:
            kind = "dirty or ahead Python" if dirty_only else "Python"
            out(f"No {kind} repos found in {root}\n")
        return 0

    def one(path: Path) -> RepoResult:
        """Check one repository and emit an optional progress line."""
        result = check_repo(path, steps, run, timeout, no_sync=no_sync)
        if progress:
            verdict = (
                "errors" if result.errored else "failed" if result.failed else "ok"
            )
            progress(f"{result.name}: {verdict} ({result.seconds:.0f}s)\n")
        return result

    with ThreadPoolExecutor(max_workers=max(1, min(jobs, len(repos)))) as pool:
        results = list(pool.map(one, repos))

    out(
        render_json(results, without)
        if as_json
        else render_report(results, steps, without, color, tail)
    )
    if any(r.errored for r in results):
        return 2
    return 1 if any(r.failed for r in results) else 0


def step_list(text: str) -> list[str]:
    """argparse type: a comma-separated subset of STEPS, kept in STEPS order."""
    chosen = {part.strip() for part in text.split(",") if part.strip()}
    unknown = chosen - set(STEPS)
    if unknown or not chosen:
        raise argparse.ArgumentTypeError(
            f"choose from {', '.join(STEPS)}, separated by commas"
        )
    return [s for s in STEPS if s in chosen]


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `check-all`."""
    parser = argparse.ArgumentParser(
        description="Run lint, format, type checks and tests in every sibling repo."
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
        "--steps",
        type=step_list,
        default=list(STEPS),
        help=f"comma-separated steps to run (default: {','.join(STEPS)})",
    )
    parser.add_argument(
        "--jobs",
        type=positive_int,
        default=DEFAULT_JOBS,
        help=f"repos checked at once (default: {DEFAULT_JOBS}); "
        "steps within a repo always run one after another",
    )
    parser.add_argument(
        "--timeout",
        type=positive_int,
        default=DEFAULT_TIMEOUT,
        help=f"seconds allowed per step (default: {DEFAULT_TIMEOUT})",
    )
    parser.add_argument(
        "--tail",
        type=non_negative_int,
        default=DEFAULT_TAIL,
        help=f"output lines shown per failed step, 0 for all (default: {DEFAULT_TAIL})",
    )
    parser.add_argument(
        "--dirty",
        action="store_true",
        help="check only Python repos with uncommitted changes or unpushed commits",
    )
    parser.add_argument(
        "--no-sync",
        action="store_true",
        help="skip 'uv sync --locked' and run checks directly with 'uv run --no-sync'",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the results as JSON",
    )
    args = parser.parse_args(argv)

    for tool in ("uv", *(["git"] if args.dirty else [])):
        if shutil.which(tool) is None:
            print(f"check-all: {tool} was not found on PATH", file=sys.stderr)
            return 2

    configure_utf8_stdio()
    try:
        return check_all(
            args.root,
            names=args.repo,
            steps=args.steps,
            jobs=args.jobs,
            timeout=args.timeout,
            tail=args.tail,
            dirty_only=args.dirty,
            no_sync=args.no_sync,
            as_json=args.json,
            color=should_color(as_json=args.json),
            progress=(
                (lambda text: print(text, end="", file=sys.stderr, flush=True))
                if not args.json and sys.stderr.isatty()
                else None
            ),
        )
    except LookupError as exc:
        print(f"check-all: {exc.args[0]}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
