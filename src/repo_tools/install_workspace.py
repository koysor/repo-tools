"""Set up this machine for the sibling repos: workspace CLAUDE.md and shared skills.

1. Copies workspace/CLAUDE.md into the folder that holds the sibling repos (the
   parent of repo-tools, or --root).  Claude Code reads CLAUDE.md files from
   parent folders, so the copy gives every repo the shared guidance.  It is a
   plain copy rather than an @import, because Claude Code asks for approval of
   an import from outside the project once per repo.  A copy that differs from
   what would be written is backed up to CLAUDE.md.bak before being replaced.
   If the repos folder has a CLAUDE.private.md (guidance about private repos,
   which must never be committed to this public repo), it is appended to the
   copy.
2. Makes sure the koysor-skills plugin from this repo's marketplace is installed
   at user scope, adding the marketplace and installing the plugin if they are
   missing (and, with --update, updating both).  Skipped if `claude` is not on
   PATH.
3. Verifies the installed plugin version against .claude-plugin/plugin.json in
   this checkout.  --check fails when they differ; --update lists the plugins
   again afterwards and warns if the installed version is still older (usually
   a version bump that has not been pushed to koysor/repo-tools yet).
"""

import argparse
import json
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .cli import add_root_argument, configure_utf8_stdio, last_line
from .workspace import (
    MARKETPLACE,
    MARKETPLACE_SOURCE,
    PLUGIN,
    PLUGIN_MANIFEST,
    WORKSPACE_HEADER,
    WORKSPACE_PRIVATE,
    WORKSPACE_SOURCE,
    compare_versions,
    local_plugin_version,
    render_workspace_claude,
)

SOURCE = WORKSPACE_SOURCE
PRIVATE = WORKSPACE_PRIVATE
HEADER = WORKSPACE_HEADER
CLAUDE_TIMEOUT = 180

ClaudeRunner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]

rendered = render_workspace_claude
local_version = local_plugin_version
_compare = compare_versions


class ClaudeError(Exception):
    """A claude CLI command failed."""


def install(root: Path, *, check: bool, source: Path = SOURCE) -> int:
    """Write (or with check, compare) root/CLAUDE.md; return the exit code."""
    target = root / "CLAUDE.md"
    private = root / PRIVATE
    wanted = rendered(source, private)
    current = target.read_text(encoding="utf-8") if target.exists() else None

    if current == wanted:
        print(f"{target} is up to date")
        return 0
    if check:
        state = "missing" if current is None else "out of date"
        print(f"{target} is {state}; run install-workspace to update it")
        return 1

    if current is not None:
        backup = target.with_name("CLAUDE.md.bak")
        shutil.copyfile(target, backup)
        print(f"Backed up the old copy to {backup}")
    target.write_text(wanted, encoding="utf-8", newline="\n")
    extra = f" and {private}" if private.is_file() else ""
    print(f"Wrote {target} from {source}{extra}")
    return 0


def claude_runner(executable: str) -> ClaudeRunner:
    """Return a runner for the claude CLI at executable, which never prompts."""

    def run(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        """Execute `claude` with `args`, stdin closed, and a bounded timeout."""
        return subprocess.run(  # noqa: S603 - fixed argv, no shell
            [executable, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=CLAUDE_TIMEOUT,
        )

    return run


def _invoke(claude: ClaudeRunner, args: Sequence[str]) -> str:
    """Run a claude command; return its stdout or raise ClaudeError."""
    try:
        done = claude(args)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ClaudeError(f"claude {' '.join(args)}: {error}") from error
    if done.returncode != 0:
        raise ClaudeError(f"claude {' '.join(args)}: {last_line(done)}")
    return done.stdout


def _run(claude: ClaudeRunner, args: Sequence[str]) -> str:
    """Run a claude command; return its last output line."""
    lines = _invoke(claude, args).strip().splitlines()
    return lines[-1] if lines else "done"


def _json(claude: ClaudeRunner, args: Sequence[str]) -> list[dict[str, Any]]:
    """Run a claude --json command; return the list it prints."""
    stdout = _invoke(claude, args)
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as error:
        raise ClaudeError(f"claude {' '.join(args)}: not JSON ({error})") from error
    return data if isinstance(data, list) else []


def _installed_version(plugin: dict[str, Any]) -> str | None:
    """Return the installed plugin's version string, or None if missing."""
    version = plugin.get("version")
    return version if isinstance(version, str) else None


def _find_plugin(claude: ClaudeRunner) -> dict[str, Any] | None:
    """Return the metadata dict for `PLUGIN` from `claude plugin list --json`."""
    plugins = _json(claude, ["plugin", "list", "--json"])
    return next((p for p in plugins if p.get("id") == PLUGIN), None)


RUN_UPDATE = "run install-workspace --update"
NOT_PUSHED = f"has the version bump been pushed to {MARKETPLACE_SOURCE}?"


def _report_version(
    plugin: dict[str, Any], local: str | None, *, stale_hint: str, stale_status: int
) -> int:
    """Compare the installed plugin's version with this checkout's.

    If the installed version is older, print stale_hint and return stale_status;
    otherwise return 0.
    """
    installed = _installed_version(plugin)
    order = _compare(installed, local)
    if local is None:
        print(f"Could not read the version in {PLUGIN_MANIFEST}; skipped the check")
        return 0
    if order is None:
        print(f"{PLUGIN} reports no version; skipped the version check")
        return 0
    if order < 0:
        print(
            f"{PLUGIN} {installed} is installed but this checkout has {local}; "
            f"{stale_hint}"
        )
        return stale_status
    if order > 0:
        print(
            f"{PLUGIN} {installed} is newer than this checkout's {local}; "
            "pull repo-tools"
        )
    return 0


def setup_plugin(
    claude: ClaudeRunner | None, *, check: bool, update: bool, local: str | None
) -> int:
    """Make sure the shared skills plugin is installed and current.

    local is the version in this checkout's plugin.json (see local_version).
    Return the exit code.
    """
    if claude is None:
        print("claude is not on PATH; skipping the koysor-skills plugin setup")
        return 0
    try:
        marketplaces = _json(claude, ["plugin", "marketplace", "list", "--json"])
        has_marketplace = any(m.get("name") == MARKETPLACE for m in marketplaces)
        plugin = _find_plugin(claude)

        if check:
            missing = [
                name
                for name, present in (
                    (f"marketplace {MARKETPLACE}", has_marketplace),
                    (f"plugin {PLUGIN}", plugin is not None),
                )
                if not present
            ]
            if missing or plugin is None:
                print(
                    f"Missing {' and '.join(missing)}; run install-workspace to install"
                )
                return 1
            _report_installed(plugin)
            return _report_version(plugin, local, stale_hint=RUN_UPDATE, stale_status=1)

        if not has_marketplace:
            print(f"Adding marketplace {MARKETPLACE} from {MARKETPLACE_SOURCE}")
            print(_run(claude, ["plugin", "marketplace", "add", MARKETPLACE_SOURCE]))
        elif update:
            print(_run(claude, ["plugin", "marketplace", "update", MARKETPLACE]))

        if plugin is None:
            print(f"Installing {PLUGIN} at user scope")
            print(_run(claude, ["plugin", "install", PLUGIN, "--scope", "user"]))
            plugin = _find_plugin(claude)
            if plugin is None:
                raise ClaudeError(f"{PLUGIN} is not listed after installing it")
            _report_installed(plugin)
            return _report_version(plugin, local, stale_hint=NOT_PUSHED, stale_status=1)
        if not update:
            _report_installed(plugin)
            return _report_version(plugin, local, stale_hint=RUN_UPDATE, stale_status=0)

        before = _installed_version(plugin)
        print(_run(claude, ["plugin", "update", PLUGIN]))
        plugin = _find_plugin(claude)
        if plugin is None:
            raise ClaudeError(f"{PLUGIN} is not listed after updating it")
        after = _installed_version(plugin)
        if after != before:
            print(f"Updated {PLUGIN} {before} -> {after}")
        else:
            print(f"{PLUGIN} is already at {after}")
        return _report_version(plugin, local, stale_hint=NOT_PUSHED, stale_status=1)
    except ClaudeError as error:
        print(f"install-workspace: {error}", file=sys.stderr)
        return 2


def _report_installed(plugin: dict[str, Any]) -> None:
    """Print installation scope, version, and enabled state for `plugin`."""
    version = plugin.get("version", "?")
    scope = plugin.get("scope", "?")
    if plugin.get("enabled", True):
        print(f"{PLUGIN} {version} is installed ({scope} scope)")
    else:
        print(
            f"{PLUGIN} {version} is installed ({scope} scope) but disabled; "
            f"enable it with: claude plugin enable {PLUGIN}"
        )


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `install-workspace`."""
    parser = argparse.ArgumentParser(
        description="Set up this machine: copy workspace/CLAUDE.md into the folder "
        "holding the repos and install the koysor-skills plugin."
    )
    add_root_argument(parser)
    parser.add_argument(
        "--check",
        action="store_true",
        help="report only; exit 1 if the copy or the plugin is missing or out of "
        "date (the plugin is compared with .claude-plugin/plugin.json)",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="also update the repo-tools marketplace and the koysor-skills plugin, "
        "then confirm the installed version; exit 1 if it is still older than "
        ".claude-plugin/plugin.json",
    )
    parser.add_argument(
        "--no-plugin", action="store_true", help="skip the plugin setup"
    )
    args = parser.parse_args(argv)
    # The claude CLI prints symbols such as a check mark, which a cp1252
    # console (Windows, piped output) cannot encode.
    configure_utf8_stdio(include_stderr=True)
    if not args.root.is_dir():
        print(f"install-workspace: {args.root} is not a directory", file=sys.stderr)
        return 2

    status = install(args.root, check=args.check)
    if not args.no_plugin:
        executable = shutil.which("claude")
        claude = claude_runner(executable) if executable else None
        status = max(
            status,
            setup_plugin(
                claude, check=args.check, update=args.update, local=local_version()
            ),
        )
    return status


if __name__ == "__main__":
    sys.exit(main())
