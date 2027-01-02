"""Fail if skills or agents changed without a plugin version bump.

CI runs this on pull requests: `claude plugin update` only picks up a change
when the version in .claude-plugin/plugin.json goes up.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from .cli import REPO_ROOT
from .git import RepoError, git_out
from .workspace import compare_versions

PLUGIN_PATHS = ("skills", "agents")
MANIFEST = ".claude-plugin/plugin.json"


def version_at(repo: Path, ref: str) -> str | None:
    """Return the plugin version committed at `ref`, or None if there is none."""
    if not git_out(repo, "ls-tree", "--name-only", ref, "--", MANIFEST):
        return None
    try:
        data = json.loads(git_out(repo, "show", f"{ref}:{MANIFEST}"))
    except ValueError:
        return None
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) else None


def check(repo: Path, base: str) -> str | None:
    """Return why HEAD needs a version bump over `base`, or None if it does not."""
    changed = git_out(
        repo, "diff", "--name-only", f"{base}...HEAD", "--", *PLUGIN_PATHS
    )
    if not changed:
        return None
    old, new = version_at(repo, base), version_at(repo, "HEAD")
    if new is None:
        return f"{MANIFEST} has no version"
    if old is None or compare_versions(old, new) == -1:
        return None
    files = ", ".join(changed.splitlines())
    return f"bump version in {MANIFEST} above {old} (it is {new}): {files} changed"


def main(argv: Sequence[str] | None = None) -> int:
    """Exit 0 if no bump is needed, 1 if one is missing, 2 if git failed."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("base", help="ref the change will be merged into")
    args = parser.parse_args(argv)
    try:
        problem = check(REPO_ROOT, args.base)
    except RepoError as error:
        print(error, file=sys.stderr)
        return 2
    if problem:
        print(problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
