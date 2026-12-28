"""Check that this machine matches the SETUP.md requirements.

Runs read-only checks for:

    git        installed and >= 2.21 (needed for `%as` date format)
    uv         installed
    gh         installed, logged in to github.com, and has repo/read:org/workflow
    ssh        `git push --dry-run` works in repo-tools (skipped with --offline)
    claude     optional; if present, koysor-skills plugin is installed & current
    workspace  <root>/CLAUDE.md matches workspace/CLAUDE.md (+ CLAUDE.private.md)
    repos      <root> exists and contains sibling git repos
"""

import argparse
import enum
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .cli import (
    GREEN,
    RED,
    REPO_ROOT,
    YELLOW,
    add_root_argument,
    configure_utf8_stdio,
    last_line,
    make_painter,
    should_color,
)
from .git import discover_repos
from .workspace import (
    PLUGIN,
    WORKSPACE_PRIVATE,
    WORKSPACE_SOURCE,
    compare_versions,
    local_plugin_version,
    render_workspace_claude,
)

MIN_GIT_VERSION = (2, 21)
REQUIRED_GH_SCOPES = ("repo", "read:org", "workflow")
DEFAULT_TIMEOUT = 30

GIT_VERSION = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")
GH_SCOPES_LINE = re.compile(r"Token scopes:\s*(.+)", re.IGNORECASE)

CmdRunner = Callable[
    [Path | None, Sequence[str], float], subprocess.CompletedProcess[str]
]


class Status(enum.StrEnum):
    """Outcome status for a single machine health check."""

    OK = "ok"
    WARN = "warn"
    FAIL = "FAIL"
    SKIP = "skip"


@dataclass(frozen=True, slots=True)
class CheckResult:
    """Result of one `doctor` check."""

    name: str
    status: Status
    detail: str


def run_cmd(
    cwd: Path | None, args: Sequence[str], timeout: float = DEFAULT_TIMEOUT
) -> subprocess.CompletedProcess[str]:
    """Run a command with stdin closed and prompts disabled."""
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        list(args),
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        timeout=timeout,
        env={
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "GH_PROMPT_DISABLED": "1",
            "GH_NO_UPDATE_NOTIFIER": "1",
            "NO_COLOR": "1",
        },
    )


def _safe_run(
    run: CmdRunner,
    cwd: Path | None,
    args: Sequence[str],
    timeout: float = DEFAULT_TIMEOUT,
) -> subprocess.CompletedProcess[str] | str:
    """Execute `run` and return either the CompletedProcess or an error message."""
    try:
        return run(cwd, args, timeout)
    except subprocess.TimeoutExpired:
        return f"timed out after {timeout:g}s"
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)


def check_git(run: CmdRunner, which: Callable[[str], str | None]) -> CheckResult:
    """Check that `git` is installed and meets `MIN_GIT_VERSION`."""
    if which("git") is None:
        return CheckResult("git", Status.FAIL, "not found on PATH")
    done = _safe_run(run, None, ["git", "--version"], DEFAULT_TIMEOUT)
    if isinstance(done, str):
        return CheckResult("git", Status.FAIL, done)
    if done.returncode != 0:
        return CheckResult("git", Status.FAIL, last_line(done))
    text = done.stdout.strip()
    match = GIT_VERSION.search(text)
    if not match:
        return CheckResult("git", Status.WARN, f"could not parse version from {text!r}")
    version = (int(match[1]), int(match[2]))
    if version < MIN_GIT_VERSION:
        min_str = ".".join(map(str, MIN_GIT_VERSION))
        return CheckResult("git", Status.FAIL, f"{text} (need >= {min_str})")
    return CheckResult("git", Status.OK, text)


def check_uv(run: CmdRunner, which: Callable[[str], str | None]) -> CheckResult:
    """Check that `uv` is installed on PATH."""
    if which("uv") is None:
        return CheckResult("uv", Status.FAIL, "not found on PATH")
    done = _safe_run(run, None, ["uv", "--version"], DEFAULT_TIMEOUT)
    if isinstance(done, str):
        return CheckResult("uv", Status.FAIL, done)
    if done.returncode != 0:
        return CheckResult("uv", Status.FAIL, last_line(done))
    return CheckResult("uv", Status.OK, done.stdout.strip())


def parse_gh_scopes(output: str) -> set[str] | None:
    """Extract token scope names from `gh auth status` output, or None."""
    match = GH_SCOPES_LINE.search(output)
    if not match:
        return None
    raw = match[1].strip()
    scopes = {part.strip().strip("'\"") for part in raw.split(",")}
    return {s for s in scopes if s}


def check_gh(run: CmdRunner, which: Callable[[str], str | None]) -> CheckResult:
    """Check that `gh` is logged in to github.com with the required token scopes."""
    if which("gh") is None:
        return CheckResult("gh", Status.FAIL, "not found on PATH")
    done = _safe_run(
        run, None, ["gh", "auth", "status", "--hostname", "github.com"], DEFAULT_TIMEOUT
    )
    if isinstance(done, str):
        return CheckResult("gh", Status.FAIL, done)
    combined = f"{done.stdout}\n{done.stderr}"
    if done.returncode != 0:
        detail = last_line(done)
        hint = "" if "gh auth login" in detail else "; run 'gh auth login'"
        return CheckResult(
            "gh", Status.FAIL, f"not logged in to github.com ({detail}{hint})"
        )
    scopes = parse_gh_scopes(combined)
    if scopes is None:
        return CheckResult("gh", Status.OK, "logged in to github.com")
    missing = [s for s in REQUIRED_GH_SCOPES if s not in scopes]
    if missing:
        return CheckResult(
            "gh",
            Status.WARN,
            f"logged in, missing scope(s): {', '.join(missing)}",
        )
    return CheckResult("gh", Status.OK, f"logged in ({', '.join(REQUIRED_GH_SCOPES)})")


def check_ssh(
    repo_root: Path,
    run: CmdRunner,
    which: Callable[[str], str | None],
    *,
    offline: bool,
) -> CheckResult:
    """Verify SSH/remote push access via `git push --dry-run` unless offline."""
    if offline:
        return CheckResult("ssh", Status.SKIP, "skipped (--offline)")
    if which("git") is None:
        return CheckResult("ssh", Status.SKIP, "skipped (git not on PATH)")
    done = _safe_run(run, repo_root, ["git", "push", "--dry-run"], DEFAULT_TIMEOUT)
    if isinstance(done, str):
        return CheckResult("ssh", Status.FAIL, done)
    if done.returncode != 0:
        return CheckResult(
            "ssh", Status.FAIL, f"push --dry-run failed: {last_line(done)}"
        )
    return CheckResult("ssh", Status.OK, "git push --dry-run ok")


def check_claude_plugin(
    run: CmdRunner,
    which: Callable[[str], str | None],
    *,
    local_version: str | None = None,
) -> CheckResult:
    """Check whether the optional `koysor-skills` plugin is installed and current."""
    if which("claude") is None:
        return CheckResult("claude", Status.SKIP, "not on PATH (optional)")
    done = _safe_run(run, None, ["claude", "plugin", "list", "--json"], DEFAULT_TIMEOUT)
    if isinstance(done, str):
        return CheckResult("claude", Status.FAIL, done)
    if done.returncode != 0:
        return CheckResult("claude", Status.FAIL, last_line(done))
    try:
        plugins = json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        return CheckResult("claude", Status.FAIL, f"invalid plugin list JSON: {exc}")
    plugin = (
        next(
            (p for p in plugins if isinstance(p, dict) and p.get("id") == PLUGIN),
            None,
        )
        if isinstance(plugins, list)
        else None
    )
    if plugin is None:
        return CheckResult(
            "claude", Status.WARN, f"{PLUGIN} not installed (run install-workspace)"
        )
    installed = plugin.get("version")
    installed_str = installed if isinstance(installed, str) else None
    if not plugin.get("enabled", True):
        return CheckResult(
            "claude", Status.WARN, f"{PLUGIN} {installed_str or '?'} is disabled"
        )
    order = compare_versions(installed_str, local_version)
    if order is not None and order < 0:
        return CheckResult(
            "claude",
            Status.WARN,
            f"{PLUGIN} {installed_str} installed, checkout has {local_version} "
            "(run install-workspace --update)",
        )
    return CheckResult("claude", Status.OK, f"{PLUGIN} {installed_str or '?'} enabled")


def check_workspace(root: Path, *, source: Path = WORKSPACE_SOURCE) -> CheckResult:
    """Check that `<root>/CLAUDE.md` matches the rendered workspace guidance."""
    target = root / "CLAUDE.md"
    if not target.is_file():
        return CheckResult(
            "workspace", Status.WARN, f"{target} missing (run install-workspace)"
        )
    wanted = render_workspace_claude(source, root / WORKSPACE_PRIVATE)
    current = target.read_text(encoding="utf-8")
    if current != wanted:
        return CheckResult(
            "workspace",
            Status.WARN,
            f"{target} is out of date (run install-workspace)",
        )
    return CheckResult("workspace", Status.OK, f"{target} is up to date")


def check_repos(root: Path) -> CheckResult:
    """Count the sibling git repositories found under `root`."""
    repos = discover_repos(root)
    if not repos:
        return CheckResult("repos", Status.WARN, f"no git repos found in {root}")
    return CheckResult("repos", Status.OK, f"{len(repos)} git repos in {root}")


def run_checks(
    root: Path,
    *,
    repo_root: Path = REPO_ROOT,
    offline: bool = False,
    run: CmdRunner = run_cmd,
    which: Callable[[str], str | None] = shutil.which,
    source: Path = WORKSPACE_SOURCE,
    local_version: str | None = None,
) -> list[CheckResult]:
    """Run every doctor check and return the structured results."""
    version = local_version if local_version is not None else local_plugin_version()
    return [
        check_git(run, which),
        check_uv(run, which),
        check_gh(run, which),
        check_ssh(repo_root, run, which, offline=offline),
        check_claude_plugin(run, which, local_version=version),
        check_workspace(root, source=source),
        check_repos(root),
    ]


def render_report(results: Sequence[CheckResult], *, color: bool = False) -> str:
    """Format `doctor` results as an aligned status table."""
    paint_for = {Status.OK: GREEN, Status.WARN: YELLOW, Status.FAIL: RED}
    paint = make_painter(color)

    width = max(len(r.name) for r in results) if results else 0
    lines = []
    for result in results:
        label = paint(str(result.status).ljust(4), paint_for.get(result.status))
        lines.append(f"{label}  {result.name.ljust(width)}  {result.detail}")
    return "\n".join(lines) + "\n"


def render_json(results: Sequence[CheckResult]) -> str:
    """Format `doctor` results as machine-readable JSON."""
    payload = [
        {"name": r.name, "status": str(r.status), "detail": r.detail} for r in results
    ]
    return (
        json.dumps(
            {
                "ok": not any(r.status is Status.FAIL for r in results),
                "checks": payload,
            },
            indent=2,
        )
        + "\n"
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `doctor`."""
    parser = argparse.ArgumentParser(
        description="Verify that this machine matches SETUP.md requirements."
    )
    add_root_argument(parser)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="skip network checks (git push --dry-run)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the report as JSON",
    )
    args = parser.parse_args(argv)

    if not args.root.is_dir():
        print(f"doctor: {args.root} is not a folder", file=sys.stderr)
        return 2

    configure_utf8_stdio()
    results = run_checks(args.root, offline=args.offline)
    color = should_color(as_json=args.json)
    output = render_json(results) if args.json else render_report(results, color=color)
    print(output, end="")
    return 1 if any(r.status is Status.FAIL for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
