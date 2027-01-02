import json
import subprocess

import pytest

from repo_tools.check_plugin_version import check
from repo_tools.git import RepoError


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _commit(repo, files):
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "change")


def _manifest(version):
    return {".claude-plugin/plugin.json": json.dumps({"version": version})}


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "t")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    _commit(tmp_path, {**_manifest("0.2.0"), "skills/a/SKILL.md": "one"})
    _git(tmp_path, "switch", "-c", "feature")
    return tmp_path


def test_other_changes_need_no_bump(repo):
    _commit(repo, {"README.md": "hello"})
    assert check(repo, "main") is None


@pytest.mark.parametrize("path", ["skills/a/SKILL.md", "agents/b.md"])
def test_plugin_change_without_bump_fails(repo, path):
    _commit(repo, {path: "two"})
    assert path in (check(repo, "main") or "")


def test_plugin_change_with_bump_passes(repo):
    _commit(repo, {**_manifest("0.10.0"), "skills/a/SKILL.md": "two"})
    assert check(repo, "main") is None


def test_bump_already_taken_on_base_fails(repo):
    _commit(repo, {**_manifest("0.3.0"), "skills/a/SKILL.md": "two"})
    _git(repo, "switch", "main")
    _commit(repo, _manifest("0.3.0"))
    _git(repo, "switch", "feature")
    assert check(repo, "main") is not None


def test_unknown_base_raises(repo):
    with pytest.raises(RepoError):
        check(repo, "nope")
