"""Shared git subprocess, repository discovery, and state helpers."""

import os
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .cli import last_line

DEPENDENCY_FILES = ("pyproject.toml", "uv.lock")
FIELD_SEP = "\x1f"
GIT_TIMEOUT = 30
FETCH_TIMEOUT = 60

# Directories/files under .git that mean another operation owns the repo.
OPERATION_MARKERS = (
    ("rebase-merge", "rebase"),
    ("rebase-apply", "rebase"),
    ("MERGE_HEAD", "merge"),
    ("CHERRY_PICK_HEAD", "cherry-pick"),
    ("REVERT_HEAD", "revert"),
    ("BISECT_LOG", "bisect"),
)


class RepoError(Exception):
    """A git command we depend on failed, so the repo's state is unknown."""


@dataclass(frozen=True, slots=True)
class Commit:
    """Summary metadata for a single git commit."""

    sha: str
    date: str
    author: str
    subject: str

    @classmethod
    def parse(cls, line: str) -> Commit:
        """Parse a `%h<sep>%as<sep>%an<sep>%s` line.

        git_out strips its output and str.strip() treats the separator as
        whitespace, so a commit with an empty subject arrives one field short.
        """
        fields = line.split(FIELD_SEP, 3)
        fields += [""] * (4 - len(fields))
        return cls(*fields)


def run_git(
    path: Path, *args: str, timeout: float | None = GIT_TIMEOUT
) -> subprocess.CompletedProcess[str]:
    """Run git in `path` without any way to prompt the user.

    stdin is closed, GIT_TERMINAL_PROMPT is off, and the child gets its own
    session so it has no controlling terminal: ssh passphrase and host-key
    prompts fail instead of fighting the interactive prompt for the tty.
    """
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["git", *args],  # noqa: S607 - git is looked up on PATH on purpose
        cwd=path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        timeout=timeout,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )


def git_out(path: Path, *args: str) -> str:
    """Stdout of a git command that must succeed; RepoError otherwise."""
    done = run_git(path, *args)
    if done.returncode != 0:
        raise RepoError(f"git {args[0]} failed: {last_line(done)}")
    return done.stdout.strip()


def discover_repos(root: Path) -> list[Path]:
    """Return the child directories of `root` that are git repos."""
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / ".git").exists())


def select_repos(
    root: Path,
    names: Sequence[str] = (),
    discover: Callable[[Path], list[Path]] | None = None,
) -> list[Path]:
    """Return discovered git repos in `root`, optionally filtered by `names`.

    Raises LookupError when `names` asks for a repo that is not in `root`.
    """
    repos = (discover or discover_repos)(root)
    if not names:
        return repos
    known = {p.name: p for p in repos}
    missing = [n for n in names if n not in known]
    if missing:
        raise LookupError(f"no git repo named {', '.join(missing)} in {root}")
    return [known[n] for n in dict.fromkeys(names)]


def in_progress_operation(path: Path) -> str | None:
    """Name the rebase/merge/cherry-pick/... that is mid-flight in `path`."""
    git_dir = Path(git_out(path, "rev-parse", "--absolute-git-dir"))
    for marker, operation in OPERATION_MARKERS:
        if (git_dir / marker).exists():
            return operation
    return None


def fetch_prune(path: Path) -> str | None:
    """Fetch `path` from its remotes; return why that failed, or None on success.

    --prune rewrites remote-tracking refs, even for read-only callers.
    """
    try:
        fetched = run_git(path, "fetch", "--prune", timeout=FETCH_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"timed out after {FETCH_TIMEOUT}s"
    if fetched.returncode == 0:
        return None
    return last_line(fetched)
