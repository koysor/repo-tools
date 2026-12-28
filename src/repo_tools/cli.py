"""Shared CLI, terminal formatting, and argument-parsing helpers."""

import argparse
import enum
import io
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ROOT = REPO_ROOT.parent

# ANSI SGR style codes shared across terminal reporters.
BOLD = "1"
RED = "31"
GREEN = "32"
YELLOW = "33"

Painter = Callable[[str, str | None], str]


class Choice(enum.Enum):
    """User response for an interactive per-repo or per-PR confirmation prompt."""

    YES = enum.auto()
    NO = enum.auto()
    QUIT = enum.auto()


def add_root_argument(parser: argparse.ArgumentParser) -> None:
    """Add ``--root [PATH]``; a bare ``--root`` means the parent of repo-tools."""
    parser.add_argument(
        "--root",
        type=Path,
        nargs="?",
        const=DEFAULT_ROOT,
        default=DEFAULT_ROOT,
        metavar="PATH",
        help="directory containing the repos (default, or with no PATH: "
        "the parent of this repo)",
    )


def positive_int(text: str) -> int:
    """argparse type: reject values below 1."""
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be 1 or more, not {value}")
    return value


def non_negative_int(text: str) -> int:
    """argparse type: reject negative counts instead of misreading them."""
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, not {value}")
    return value


def last_line(done: subprocess.CompletedProcess[str]) -> str:
    """Return the last non-empty stderr/stdout line, or the exit status."""
    lines = (done.stderr or done.stdout).strip().splitlines()
    return lines[-1] if lines else f"exit status {done.returncode}"


def should_color(*, as_json: bool = False) -> bool:
    """Return whether ANSI colours should be emitted to stdout.

    Honours the ``NO_COLOR`` convention: any non-empty value disables colour.
    """
    return sys.stdout.isatty() and not as_json and not os.environ.get("NO_COLOR")


def make_painter(color: bool) -> Painter:
    """Return a function that wraps text in an ANSI style when colour is enabled."""

    def paint(text: str, code: str | None) -> str:
        """Apply ANSI SGR ``code`` to ``text`` when colour output is active."""
        return f"\033[{code}m{text}\033[0m" if color and code else text

    return paint


def configure_utf8_stdio(*, include_stderr: bool = False) -> None:
    """Reconfigure stdout (and optionally stderr) to UTF-8 with replacement.

    Windows consoles and pipes often default to cp1252, which cannot encode
    non-ASCII repo paths or symbols printed by tools like ``claude``.
    """
    streams = (sys.stdout, sys.stderr) if include_stderr else (sys.stdout,)
    for stream in streams:
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
