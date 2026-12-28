"""Shared workspace CLAUDE.md and plugin manifest helpers."""

import json
from pathlib import Path

from .cli import REPO_ROOT

WORKSPACE_SOURCE = REPO_ROOT / "workspace" / "CLAUDE.md"
WORKSPACE_PRIVATE = "CLAUDE.private.md"
WORKSPACE_HEADER = (
    "<!-- Copied from repo-tools/workspace/CLAUDE.md by repo-tools "
    "install-workspace. Edit that file, not this copy. -->\n\n"
)

PLUGIN_MANIFEST = REPO_ROOT / ".claude-plugin" / "plugin.json"
MARKETPLACE_SOURCE = "koysor/repo-tools"
MARKETPLACE = "repo-tools"
PLUGIN = "koysor-skills@repo-tools"


def render_workspace_claude(
    source: Path = WORKSPACE_SOURCE, private: Path | None = None
) -> str:
    """Return the text the copy in the repos folder should contain.

    `private`, when it exists, is appended after the shared guidance.
    """
    text = WORKSPACE_HEADER + source.read_text(encoding="utf-8")
    if private is not None and private.is_file():
        extra = private.read_text(encoding="utf-8").strip()
        if extra:
            note = f"<!-- Appended from {WORKSPACE_PRIVATE}, which is not in git. -->"
            text = f"{text.rstrip()}\n\n{note}\n\n{extra}\n"
    return text


def local_plugin_version(manifest: Path = PLUGIN_MANIFEST) -> str | None:
    """Return the plugin version in this checkout's plugin.json, or None."""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) else None


def _version_key(version: str) -> tuple[int, ...] | None:
    """Parse a dotted numeric version string into a comparable int tuple."""
    try:
        return tuple(int(part) for part in version.split("."))
    except ValueError:
        return None


def compare_versions(installed: str | None, local: str | None) -> int | None:
    """Compare versions: -1 installed is older, 0 same, 1 newer, None unknown.

    Two different versions that do not both parse as dotted numbers count as
    older, so they are treated as needing an update.
    """
    if installed is None or local is None:
        return None
    if installed == local:
        return 0
    old, new = _version_key(installed), _version_key(local)
    if old is None or new is None:
        return -1
    return (old > new) - (old < new)
