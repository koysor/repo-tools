"""Shared GitHub CLI (`gh`) and remote slug helpers."""

import json
import os
import re
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .cli import last_line
from .git import RepoError, run_git

GH_TIMEOUT = 120
GITHUB_REMOTE = re.compile(
    r"^(?:https?://(?:[^@/]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])"
    r"(?P<slug>[\w.-]+/[\w.-]+?)(?:\.git)?/?$"
)

GhRunner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


class GhError(Exception):
    """A gh command we depend on failed, so the remote state is unknown."""


def run_gh(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run gh without any way to prompt the user."""
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["gh", *args],  # noqa: S607 - gh is looked up on PATH on purpose
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=GH_TIMEOUT,
        env={
            **os.environ,
            "GH_PROMPT_DISABLED": "1",
            "GH_NO_UPDATE_NOTIFIER": "1",
            "NO_COLOR": "1",
        },
    )


def gh_json(gh: GhRunner, args: Sequence[str]) -> Any:
    """Parsed stdout of a gh command that must succeed; GhError otherwise."""
    try:
        done = gh(args)
    except subprocess.TimeoutExpired:
        raise GhError(f"gh {args[0]} timed out after {GH_TIMEOUT}s") from None
    except (OSError, subprocess.SubprocessError) as exc:
        raise GhError(f"gh {args[0]} failed: {exc}") from exc
    if done.returncode != 0:
        raise GhError(f"gh {' '.join(args[:2])} failed: {last_line(done)}")
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise GhError(f"gh {' '.join(args[:2])} returned invalid JSON: {exc}") from exc


def github_slug(url: str) -> str | None:
    """owner/name for a GitHub remote URL (https or ssh), else None."""
    match = GITHUB_REMOTE.match(url.strip())
    return match["slug"] if match else None


def repo_slug(path: Path) -> str:
    """owner/name of the GitHub repo that `path`'s origin points at."""
    try:
        done = run_git(path, "remote", "get-url", "origin")
    except (OSError, subprocess.SubprocessError) as exc:
        raise RepoError(f"git remote failed: {exc}") from exc
    if done.returncode != 0:
        raise RepoError("no 'origin' remote")
    url = done.stdout.strip()
    slug = github_slug(url)
    if slug is None:
        raise RepoError(f"origin is not on GitHub: {url}")
    return slug
