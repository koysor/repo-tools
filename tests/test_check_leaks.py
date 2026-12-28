import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from repo_tools.check_leaks import (
    check_leaks,
    compile_patterns,
    fetch_private_repos,
    load_names_file,
    main,
    parse_staged_additions,
)
from repo_tools.gh import GhError


def git(path: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=path, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def make_repo(root: Path, name: str, files: dict[str, str] | None = None) -> Path:
    path = root / name
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    for rel, content in (files or {"README.md": "# clean\n"}).items():
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        git(path, "add", rel)
    git(path, "commit", "-q", "-m", "init")
    return path


def test_load_names_file_skips_comments_and_blanks(tmp_path):
    names_file = tmp_path / ".private-repos"
    names_file.write_text("# comment\n\nsecret-app\n  internal-notes  \n")
    assert load_names_file(names_file) == ["secret-app", "internal-notes"]


def test_compile_patterns_respects_boundaries():
    patterns = compile_patterns(["secret-app", "alpha"])
    lookup = dict(patterns)
    assert lookup["secret-app"].search("see secret-app/README.md")
    assert lookup["secret-app"].search("SECRET-APP is mentioned")
    assert not lookup["secret-app"].search("mysecret-app2")
    assert lookup["alpha"].search("repo: alpha.")
    assert not lookup["alpha"].search("alphabet")


def test_fetch_private_repos_filters_visibility():
    def fake_gh(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        assert args[:3] == ["repo", "list", "me"]
        data = [
            {"name": "public-app", "visibility": "PUBLIC"},
            {"name": "secret-app", "visibility": "PRIVATE"},
            {"name": "internal-notes", "visibility": "private"},
        ]
        return subprocess.CompletedProcess(list(args), 0, json.dumps(data), "")

    assert fetch_private_repos("me", fake_gh) == {"secret-app", "internal-notes"}


def test_fetch_private_repos_rejects_bad_payload():
    def fake_gh(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(args), 0, "{}", "")

    with pytest.raises(GhError):
        fetch_private_repos("me", fake_gh)


def test_parse_staged_additions_tracks_paths_and_line_numbers():
    diff = """\
diff --git a/README.md b/README.md
--- a/README.md
+++ b/README.md
@@ -2,0 +3,2 @@
+first added line
+second mention secret-app
"""
    assert parse_staged_additions(diff) == [
        ("README.md", 3, "first added line"),
        ("README.md", 4, "second mention secret-app"),
    ]


def test_parse_staged_additions_handles_plus_plus_content_in_hunk():
    diff = """\
diff --git a/docs/diff.md b/docs/diff.md
--- a/docs/diff.md
+++ b/docs/diff.md
@@ -1,0 +1,2 @@
++++ b/secret-app.md
+normal line
"""
    assert parse_staged_additions(diff) == [
        ("docs/diff.md", 1, "+++ b/secret-app.md"),
        ("docs/diff.md", 2, "normal line"),
    ]


def test_check_leaks_staged_handles_non_ascii_paths(tmp_path):
    repo = make_repo(tmp_path, "public-app")
    note = repo / "café" / "notes.md"
    note.parent.mkdir()
    note.write_text("mentions secret-app\n", encoding="utf-8")
    git(repo, "add", "café/notes.md")
    report, code = check_leaks(tmp_path, ["secret-app"], staged=True)
    assert code == 1
    assert "café/notes.md:1: mentions 'secret-app'" in report


def test_check_leaks_clean_and_skips_private_repos(tmp_path):
    make_repo(tmp_path, "public-app", {"README.md": "all good\n"})
    make_repo(tmp_path, "secret-app", {"README.md": "mentions secret-app\n"})
    report, code = check_leaks(tmp_path, ["secret-app"])
    assert code == 0
    assert "ok public-app" in report
    assert "Skipped (private): secret-app" in report


def test_check_leaks_detects_leak_in_tracked_file(tmp_path):
    make_repo(
        tmp_path,
        "public-app",
        {"docs/guide.md": "line 1\nsee secret-app for details\n"},
    )
    report, code = check_leaks(tmp_path, ["secret-app"])
    assert code == 1
    assert "FAIL public-app: 1 match(es)" in report
    assert "docs/guide.md:2: mentions 'secret-app'" in report


def test_check_leaks_skips_binary_files(tmp_path):
    repo = make_repo(tmp_path, "public-app")
    (repo / "blob.bin").write_bytes(b"\x00secret-app\x00")
    git(repo, "add", "blob.bin")
    git(repo, "commit", "-q", "-m", "add binary")
    _, code = check_leaks(tmp_path, ["secret-app"])
    assert code == 0


def test_check_leaks_staged_scans_only_added_lines(tmp_path):
    repo = make_repo(tmp_path, "public-app", {"README.md": "old secret-app\n"})
    # Without --staged, the pre-existing tracked leak is caught.
    assert check_leaks(tmp_path, ["secret-app"])[1] == 1
    # Staging an unrelated clean file passes under --staged.
    (repo / "clean.txt").write_text("nothing sensitive\n")
    git(repo, "add", "clean.txt")
    assert check_leaks(tmp_path, ["secret-app"], staged=True)[1] == 0
    # Staging a line with the private name fails under --staged.
    (repo / "notes.txt").write_text("do not push internal-notes\n")
    git(repo, "add", "notes.txt")
    report, code = check_leaks(tmp_path, ["secret-app", "internal-notes"], staged=True)
    assert code == 1
    assert "notes.txt:1: mentions 'internal-notes'" in report


def test_check_leaks_explicit_private_repo_is_scanned(tmp_path):
    make_repo(tmp_path, "secret-app", {"README.md": "secret-app\n"})
    _, code = check_leaks(tmp_path, ["secret-app"], names=["secret-app"])
    assert code == 1


def test_main_uses_default_names_file_and_json(tmp_path, capsys):
    make_repo(tmp_path, "public-app", {"README.md": "oops secret-app\n"})
    (tmp_path / ".private-repos").write_text("secret-app\n")
    code = main(["--root", str(tmp_path), "--json"])
    assert code == 1
    data = json.loads(capsys.readouterr().out)
    assert data["repos"][0]["hits"][0]["name"] == "secret-app"


def test_main_no_private_names_exits_zero(tmp_path, capsys):
    make_repo(tmp_path, "public-app")
    assert main(["--root", str(tmp_path)]) == 0
    assert "No private names configured" in capsys.readouterr().out


def test_main_missing_explicit_names_file_exits_two(tmp_path, capsys):
    assert main(["--root", str(tmp_path), "--names-file", str(tmp_path / "nope")]) == 2
    assert "names file not found" in capsys.readouterr().err
