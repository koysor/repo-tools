"""Scan public repos for accidental mentions of private sibling repo names.

Reads the denylist of private names from one or more sources:

    --names-file PATH   one name per line; blank lines and # comments ignored
                        (default: <root>/.private-repos, if it exists)
    --name TERM         repeatable extra name to flag
    --gh                query `gh repo list <owner> --json name,visibility`

Repos whose own name is in the private denylist are skipped automatically
unless explicitly requested with --repo.  With --staged, only lines added in
the git index (staged diff) are scanned, making it suitable as a pre-commit
hook.

Read-only: nothing is modified or committed.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .cli import (
    GREEN,
    RED,
    REPO_ROOT,
    add_root_argument,
    configure_utf8_stdio,
    make_painter,
    non_negative_int,
    should_color,
)
from .gh import GhError, GhRunner, gh_json, repo_slug, run_gh
from .git import RepoError, run_git, select_repos

DEFAULT_NAMES_FILE = ".private-repos"
REPO_LIMIT = 1000
DEFAULT_MAX_HITS = 20

HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass(frozen=True, slots=True)
class LeakHit:
    """A single occurrence of a forbidden private name in a scanned file."""

    repo: str
    path: str
    line: int
    name: str
    snippet: str


@dataclass(slots=True)
class RepoScan:
    """Leak-scan result for one sibling repository."""

    name: str
    hits: list[LeakHit] = field(default_factory=list)
    skipped_reason: str = ""
    error: str = ""

    @property
    def failed(self) -> bool:
        """Whether the scan found a leak or hit a git error."""
        return bool(self.hits or self.error)


def load_names_file(path: Path) -> list[str]:
    """Read non-empty, non-comment names from `path`."""
    names: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            names.append(line)
    return names


def fetch_private_repos(owner: str, gh: GhRunner) -> set[str]:
    """Return the owner's private GitHub repo names via `gh repo list`."""
    data = gh_json(
        gh,
        [
            "repo",
            "list",
            owner,
            "--limit",
            str(REPO_LIMIT),
            "--json",
            "name,visibility",
        ],
    )
    if not isinstance(data, list):
        raise GhError("gh repo list did not return a list")
    return {
        str(item["name"])
        for item in data
        if isinstance(item, dict)
        and str(item.get("visibility", "")).upper() == "PRIVATE"
        and item.get("name")
    }


def compile_patterns(names: Sequence[str]) -> list[tuple[str, re.Pattern[str]]]:
    """Compile case-insensitive boundary-aware patterns for each forbidden name."""
    unique = sorted({n.strip() for n in names if n.strip()}, key=lambda s: (-len(s), s))
    return [
        (
            name,
            re.compile(
                rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])",
                re.IGNORECASE,
            ),
        )
        for name in unique
    ]


def scan_lines(
    repo: str,
    rel_path: str,
    numbered_lines: Sequence[tuple[int, str]],
    patterns: Sequence[tuple[str, re.Pattern[str]]],
) -> list[LeakHit]:
    """Find matches of `patterns` in `(line_no, text)` pairs."""
    hits: list[LeakHit] = []
    for line_no, text in numbered_lines:
        for name, pattern in patterns:
            if pattern.search(text):
                hits.append(LeakHit(repo, rel_path, line_no, name, text.strip()))
    return hits


def parse_staged_additions(diff_text: str) -> list[tuple[str, int, str]]:
    """Extract `(path, new_line_no, text)` for added lines in a -U0 git diff."""
    results: list[tuple[str, int, str]] = []
    current_path: str | None = None
    line_no = 0
    in_hunk = False
    for raw in diff_text.splitlines():
        if raw.startswith("diff --git "):
            current_path = None
            in_hunk = False
            continue
        if not in_hunk and raw.startswith("+++ "):
            target = raw[4:]
            current_path = None if target == "/dev/null" else target.removeprefix("b/")
            continue
        if match := HUNK_HEADER.match(raw):
            line_no = int(match[1])
            in_hunk = True
            continue
        if not in_hunk or current_path is None:
            continue
        if raw.startswith("+"):
            results.append((current_path, line_no, raw[1:]))
            line_no += 1
    return results


def scan_repo(
    path: Path,
    patterns: Sequence[tuple[str, re.Pattern[str]]],
    *,
    staged: bool = False,
) -> RepoScan:
    """Scan a single repo's tracked files or staged diff additions."""
    scan = RepoScan(path.name)
    try:
        if staged:
            # Disable quotepath so non-ASCII filenames arrive unescaped.
            done = run_git(
                path,
                "-c",
                "core.quotepath=false",
                "diff",
                "--cached",
                "-U0",
                "--no-color",
                "--diff-filter=ACMR",
            )
            if done.returncode != 0:
                scan.error = f"git diff --cached failed: {done.stderr.strip()}"
                return scan
            by_file: dict[str, list[tuple[int, str]]] = {}
            for rel_path, line_no, text in parse_staged_additions(done.stdout):
                by_file.setdefault(rel_path, []).append((line_no, text))
            for rel_path, numbered in by_file.items():
                scan.hits.extend(scan_lines(path.name, rel_path, numbered, patterns))
            return scan

        listed = run_git(path, "ls-files", "-z")
    except (OSError, subprocess.SubprocessError) as exc:
        scan.error = str(exc)
        return scan
    if listed.returncode != 0:
        scan.error = f"git ls-files failed: {listed.stderr.strip()}"
        return scan
    for rel_path in sorted(p for p in listed.stdout.split("\0") if p):
        file_path = path / rel_path
        if not file_path.is_file():
            continue
        try:
            raw = file_path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw:
            continue  # binary file
        lines = raw.decode("utf-8", errors="replace").splitlines()
        numbered = [(idx, line) for idx, line in enumerate(lines, start=1)]
        scan.hits.extend(scan_lines(path.name, rel_path, numbered, patterns))
    return scan


def render_report(
    scans: Sequence[RepoScan],
    *,
    color: bool = False,
    max_hits: int = DEFAULT_MAX_HITS,
) -> str:
    """Human-readable leak scan report."""

    paint = make_painter(color)

    lines: list[str] = []
    for scan in scans:
        if scan.error:
            lines.append(f"{paint('ERROR', RED)} {scan.name}: {scan.error}")
            continue
        if scan.skipped_reason:
            continue
        if not scan.hits:
            lines.append(f"{paint('ok', GREEN)} {scan.name}")
            continue
        shown = scan.hits if max_hits <= 0 else scan.hits[:max_hits]
        lines.append(f"{paint('FAIL', RED)} {scan.name}: {len(scan.hits)} match(es)")
        for hit in shown:
            snippet = hit.snippet[:100] + ("..." if len(hit.snippet) > 100 else "")
            lines.append(f"  {hit.path}:{hit.line}: mentions {hit.name!r} | {snippet}")
        if len(shown) < len(scan.hits):
            lines.append(f"  ... and {len(scan.hits) - len(shown)} more")
    if not lines:
        return "No repos scanned.\n"
    skipped = [s.name for s in scans if s.skipped_reason]
    if skipped:
        lines.append(f"Skipped (private): {', '.join(skipped)}")
    return "\n".join(lines) + "\n"


def render_json(scans: Sequence[RepoScan]) -> str:
    """Machine-readable leak scan report."""
    payload = [
        {
            "name": s.name,
            "skipped_reason": s.skipped_reason,
            "error": s.error,
            "hits": [
                {
                    "path": h.path,
                    "line": h.line,
                    "name": h.name,
                    "snippet": h.snippet,
                }
                for h in s.hits
            ],
        }
        for s in scans
    ]
    return json.dumps({"repos": payload}, indent=2) + "\n"


def check_leaks(
    root: Path,
    private_names: Sequence[str],
    *,
    names: Sequence[str] = (),
    staged: bool = False,
    color: bool = False,
    as_json: bool = False,
    max_hits: int = DEFAULT_MAX_HITS,
) -> tuple[str, int]:
    """Scan repos in `root` for mentions of `private_names`.

    Returns `(report_text, exit_code)`: 0 clean, 1 leaks found, 2 git error.
    Raises LookupError when `names` asks for an unknown repo.
    """
    repos = select_repos(root, names)
    patterns = compile_patterns(private_names)
    private_lower = {n.lower() for n in private_names}
    explicit = set(names)

    scans: list[RepoScan] = []
    for repo in repos:
        if repo.name.lower() in private_lower and repo.name not in explicit:
            scans.append(RepoScan(repo.name, skipped_reason="private repo"))
            continue
        scans.append(scan_repo(repo, patterns, staged=staged))

    rendered = (
        render_json(scans)
        if as_json
        else render_report(scans, color=color, max_hits=max_hits)
    )
    if any(s.error for s in scans):
        return rendered, 2
    if any(s.hits for s in scans):
        return rendered, 1
    return rendered, 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `check-leaks`."""
    parser = argparse.ArgumentParser(
        description="Scan public repos for accidental mentions of private repo names."
    )
    add_root_argument(parser)
    parser.add_argument(
        "--repo",
        action="append",
        default=[],
        metavar="NAME",
        help="scan only this repo; repeat for more (default: every non-private repo)",
    )
    parser.add_argument(
        "--names-file",
        type=Path,
        metavar="PATH",
        help=f"file listing private names, one per line "
        f"(default: <root>/{DEFAULT_NAMES_FILE} if present)",
    )
    parser.add_argument(
        "--name",
        action="append",
        default=[],
        dest="extra_names",
        metavar="TERM",
        help="additional forbidden name to flag; repeat for more",
    )
    parser.add_argument(
        "--gh",
        action="store_true",
        dest="use_gh",
        help="also fetch private repo names from GitHub via `gh repo list`",
    )
    parser.add_argument(
        "--owner",
        help="GitHub user or organisation for --gh "
        "(default: owner of repo-tools' origin)",
    )
    parser.add_argument(
        "--staged",
        action="store_true",
        help="scan only added lines in the staged git diff (for pre-commit hooks)",
    )
    parser.add_argument(
        "--max-hits",
        type=non_negative_int,
        default=DEFAULT_MAX_HITS,
        help=f"matches shown per repo, 0 for all (default: {DEFAULT_MAX_HITS})",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the report as JSON",
    )
    args = parser.parse_args(argv)

    for tool in ("git", *(["gh"] if args.use_gh else [])):
        if shutil.which(tool) is None:
            print(f"check-leaks: {tool} was not found on PATH", file=sys.stderr)
            return 2
    if not args.root.is_dir():
        print(f"check-leaks: {args.root} is not a folder", file=sys.stderr)
        return 2

    private_names: list[str] = list(args.extra_names)
    if args.names_file is not None:
        if not args.names_file.is_file():
            print(
                f"check-leaks: names file not found: {args.names_file}", file=sys.stderr
            )
            return 2
        private_names.extend(load_names_file(args.names_file))
    else:
        default_file = args.root / DEFAULT_NAMES_FILE
        if default_file.is_file():
            private_names.extend(load_names_file(default_file))

    if args.use_gh:
        try:
            owner = args.owner or repo_slug(REPO_ROOT).split("/")[0]
            private_names.extend(sorted(fetch_private_repos(owner, run_gh)))
        except (GhError, RepoError) as exc:
            print(f"check-leaks: {exc}", file=sys.stderr)
            return 2

    private_names = list(dict.fromkeys(n.strip() for n in private_names if n.strip()))
    if not private_names:
        if args.json:
            print(json.dumps({"repos": [], "note": "no private names configured"}))
        else:
            print(
                f"No private names configured. Create {args.root / DEFAULT_NAMES_FILE}, "
                "pass --names-file, --name, or --gh."
            )
        return 0

    configure_utf8_stdio()
    try:
        report, code = check_leaks(
            args.root,
            private_names,
            names=args.repo,
            staged=args.staged,
            color=should_color(as_json=args.json),
            as_json=args.json,
            max_hits=args.max_hits,
        )
    except LookupError as exc:
        print(f"check-leaks: {exc.args[0]}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    print(report, end="")
    return code


if __name__ == "__main__":
    sys.exit(main())
