"""Run the full sibling-repo sync workflow in one command.

Runs, against the folder holding the sibling repos (the parent of repo-tools,
or --root):

    1. clone-repos        offer to clone missing GitHub repos (if gh is installed)
    2. repo-status        fetch and report status of every repo (optional --ci)
    3. sync-repos         prompt (or --yes) to rebase onto incoming commits
    4. install-workspace  update workspace CLAUDE.md and koysor-skills plugin

Without an interactive terminal it skips the sync prompt and does not sync
unless --yes is given.  Exits with install-workspace's exit code.
"""

import argparse
import contextlib
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .cli import add_root_argument, configure_utf8_stdio

StepRunner = Callable[[str, Sequence[str]], int]

ANSI_COLORS = (31, 33, 32, 36, 34, 35)


@dataclass(frozen=True, slots=True)
class StepRecord:
    """Summary status for one step shown in the final completion screen."""

    state: str  # "ok", "skip", or "fail"
    text: str


def default_runner(module: str, args: Sequence[str]) -> int:
    """Invoke `python -m repo_tools.<module> *args`, sharing the terminal."""
    done = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-m", f"repo_tools.{module}", *args],
    )
    return done.returncode


def _supports_truecolor() -> bool:
    """Return True when the terminal advertises 24-bit RGB ANSI colour support."""
    return os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit") or bool(
        os.environ.get("WT_SESSION")
    )


def _hue_escape(hue: int) -> str:
    """Return a 24-bit foreground ANSI escape sequence for `hue` degrees."""
    h = ((hue % 360) + 360) % 360
    sector, rem = divmod(h, 60)
    x = 255 * rem // 60 if sector % 2 == 0 else 255 * (60 - rem) // 60
    rgb = (
        (255, x, 0),
        (x, 255, 0),
        (0, 255, x),
        (0, x, 255),
        (x, 0, 255),
        (255, 0, x),
    )[sector]
    return f"\033[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


def _rainbow(text: str, offset: int = 0, truecolor: bool = False) -> str:
    """Colorize non-space characters of `text` with a rainbow sweep."""
    out: list[str] = []
    i = offset
    for ch in text:
        if ch == " ":
            out.append(" ")
        else:
            code = _hue_escape(i * 12) if truecolor else f"\033[{ANSI_COLORS[i % 6]}m"
            out.append(f"{code}{ch}")
            i += 1
    return "".join(out) + "\033[0m"


def _shimmer(art: Sequence[str], frames: int, truecolor: bool) -> None:
    """Render ASCII art lines and slide the rainbow gradient across them."""
    sys.stdout.write("\033[?25l")
    try:
        for r, line in enumerate(art):
            sys.stdout.write(_rainbow(line, r, truecolor) + "\n")
        sys.stdout.flush()
        for frame in range(1, frames + 1):
            sys.stdout.write(f"\033[{len(art)}A\r")
            for r, line in enumerate(art):
                sys.stdout.write(_rainbow(line, frame * 2 + r, truecolor) + "\n")
            sys.stdout.flush()
            time.sleep(0.02)
    finally:
        sys.stdout.write("\033[?25h")
        sys.stdout.flush()


def _show_banner(animate: bool, truecolor: bool, out: Callable[[str], None]) -> None:
    """Display the opening `sync-check` header (animated only on a real tty)."""
    if animate:
        _shimmer(
            (
                "  +------------------+",
                "  |    sync-check    |",
                "  +------------------+",
            ),
            frames=25,
            truecolor=truecolor,
        )
        out(_rainbow("          repo status + sync", 0, truecolor) + "\n\n")
    else:
        out("== repo status + sync ==\n\n")


def _show_completion(
    steps: Sequence[StepRecord],
    *,
    animate: bool,
    truecolor: bool,
    out: Callable[[str], None],
) -> None:
    """Print the final progress animation (when enabled) and per-step summary."""
    failed = any(s.state == "fail" for s in steps)
    out("\n")
    if animate:
        width = 30
        sys.stdout.write("\033[?25l")
        try:
            for n in range(width + 1):
                bar = f"  [{'#' * n}{'.' * (width - n)}] {100 * n // width:3d}%"
                sys.stdout.write("\r" + _rainbow(bar, n, truecolor))
                sys.stdout.flush()
                time.sleep(0.02)
        finally:
            sys.stdout.write("\033[?25h\n\n")
            sys.stdout.flush()
        if failed:
            out(
                "\033[31m"
                "  +------------------+\n"
                "  | done, with errors|\n"
                "  +------------------+\n"
                "\033[0m\n"
            )
        else:
            _shimmer(
                (
                    "  +------------------+",
                    "  |    all done!     |",
                    "  +------------------+",
                ),
                frames=30,
                truecolor=truecolor,
            )
            out("\n")

    marks = {"ok": ("[ok]", 32), "fail": ("[!!]", 31), "skip": ("[--]", 90)}
    for step in steps:
        mark, color = marks.get(step.state, ("[--]", 90))
        if animate:
            out(f"  \033[{color}m{mark} {step.text}\033[0m\n")
            time.sleep(0.08)
        else:
            out(f"  {mark} {step.text}\n")


def _wait_for_keypress() -> None:
    """Block until one key is pressed so double-clicked windows stay open."""
    print()
    sys.stdout.write("  \033[90mPress any key to close...\033[0m")
    sys.stdout.flush()
    if os.name == "nt":
        import msvcrt

        msvcrt.getch()
    else:
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    print()


def run_sync_check(
    root: Path,
    *,
    yes: bool = False,
    ci: bool = False,
    uv_sync: bool = False,
    autostash: bool = False,
    interactive: bool = False,
    animate: bool = False,
    runner: StepRunner = default_runner,
    which: Callable[[str], str | None] = shutil.which,
    ask: Callable[[str], str] = input,
    out: Callable[[str], None] = lambda text: print(text, end=""),
    err: Callable[[str], None] = lambda text: print(text, end="", file=sys.stderr),
) -> tuple[list[StepRecord], int]:
    """Run all sync-check steps; returns `(step_records, install_exit_code)`."""
    truecolor = animate and _supports_truecolor()
    _show_banner(animate, truecolor, out)
    steps: list[StepRecord] = []

    if which("gh") is not None:
        clone_args = ["--root", str(root)]
        if uv_sync:
            clone_args.append("--uv-sync")
        clone_exit = runner("clone_repos", clone_args)
        if clone_exit == 0:
            steps.append(StepRecord("ok", "every GitHub repo is cloned"))
        elif clone_exit == 1:
            steps.append(
                StepRecord("skip", "some GitHub repos are not cloned (see above)")
            )
        else:
            steps.append(
                StepRecord(
                    "fail", f"clone-repos could not check GitHub (exit {clone_exit})"
                )
            )
    else:
        steps.append(StepRecord("skip", "clone check skipped: gh is not installed"))
    out("\n")

    status_args = ["--fetch", "--root", str(root)]
    if ci:
        status_args.append("--ci")
    status_exit = runner("repo_status", status_args)
    if status_exit == 2:
        err("warning: repo-status could not inspect one or more repos.\n")
        steps.append(
            StepRecord("fail", "repo status: some repos could not be inspected")
        )
    else:
        steps.append(StepRecord("ok", "repo status checked"))
    out("\n")

    run_sync = False
    if yes:
        run_sync = True
    elif interactive:
        try:
            answer = ask("Run sync-repos? [y/N] ")
        except EOFError:
            answer = ""
        run_sync = answer.strip().lower() in ("y", "yes")
    else:
        out("No interactive terminal; skipping sync-repos (use --yes to run it).\n")

    if run_sync:
        sync_args = ["--root", str(root), "--no-fetch"]
        if yes:
            sync_args.append("--yes")
        if uv_sync:
            sync_args.append("--uv-sync")
        if autostash:
            sync_args.append("--autostash")
        sync_exit = runner("sync_repos", sync_args)
        if sync_exit == 0:
            steps.append(StepRecord("ok", "repos synced"))
        else:
            steps.append(
                StepRecord(
                    "fail", f"sync-repos did not finish cleanly (exit {sync_exit})"
                )
            )
    else:
        steps.append(StepRecord("skip", "sync skipped"))
    out("\n")

    install_exit = runner("install_workspace", ["--update", "--root", str(root)])
    if install_exit == 0:
        steps.append(
            StepRecord("ok", "workspace CLAUDE.md and koysor-skills plugin updated")
        )
    else:
        steps.append(
            StepRecord("fail", f"install-workspace failed (exit {install_exit})")
        )

    _show_completion(steps, animate=animate, truecolor=truecolor, out=out)
    return steps, install_exit


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `sync-check`."""
    parser = argparse.ArgumentParser(
        description="Clone check, repo status, optional sync, and workspace update."
    )
    add_root_argument(parser)
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="run sync-repos and rebase every eligible repo without asking",
    )
    parser.add_argument(
        "--ci",
        action="store_true",
        help="include GitHub Actions CI status in repo-status",
    )
    parser.add_argument(
        "--uv-sync",
        action="store_true",
        help="run uv sync in cloned or updated repos when dependencies changed",
    )
    parser.add_argument(
        "--autostash",
        action="store_true",
        help="pass --autostash to sync-repos",
    )
    parser.add_argument(
        "--no-animate",
        action="store_true",
        help="disable ANSI banner and completion animations",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="do not wait for a key press at the end on interactive terminals",
    )
    args = parser.parse_args(argv)

    configure_utf8_stdio()
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    animate = (
        interactive
        and not args.no_animate
        and not os.environ.get("NO_COLOR")
        and os.environ.get("TERM", "dumb") != "dumb"
    )
    try:
        _, install_exit = run_sync_check(
            args.root,
            yes=args.yes,
            ci=args.ci,
            uv_sync=args.uv_sync,
            autostash=args.autostash,
            interactive=interactive,
            animate=animate,
        )
    except KeyboardInterrupt:
        return 130

    if animate and not args.no_pause:
        with contextlib.suppress(OSError, EOFError, KeyboardInterrupt):
            _wait_for_keypress()
    return install_exit


if __name__ == "__main__":
    sys.exit(main())
