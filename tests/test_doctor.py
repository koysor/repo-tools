import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

from repo_tools.doctor import (
    Status,
    check_claude_plugin,
    check_gh,
    check_git,
    check_ssh,
    check_uv,
    check_workspace,
    main,
    parse_gh_scopes,
    render_json,
    render_report,
    run_checks,
)
from repo_tools.workspace import PLUGIN, render_workspace_claude


def ok_proc(args: Sequence[str], stdout: str = "", stderr: str = ""):
    return subprocess.CompletedProcess(list(args), 0, stdout, stderr)


def fail_proc(args: Sequence[str], stdout: str = "", stderr: str = "boom"):
    return subprocess.CompletedProcess(list(args), 1, stdout, stderr)


def make_runner(responses: dict[tuple[str, ...], subprocess.CompletedProcess[str]]):
    def run(cwd: Path | None, args: Sequence[str], timeout: float):
        key = tuple(args)
        if key in responses:
            return responses[key]
        return ok_proc(args)

    return run


def all_present(_tool: str) -> str:
    return "/usr/bin/tool"


def test_check_git_version_thresholds():
    old = make_runner({("git", "--version"): ok_proc([], "git version 2.20.1")})
    new = make_runner({("git", "--version"): ok_proc([], "git version 2.43.0")})
    assert check_git(old, all_present).status is Status.FAIL
    assert check_git(new, all_present).status is Status.OK
    assert check_git(new, lambda _: None).status is Status.FAIL


def test_check_uv():
    run = make_runner({("uv", "--version"): ok_proc([], "uv 0.13.1")})
    assert check_uv(run, all_present).status is Status.OK
    assert check_uv(run, lambda _: None).status is Status.FAIL


def test_parse_gh_scopes():
    out = "Logged in\n  - Token scopes: 'gist', 'read:org', 'repo', 'workflow'\n"
    assert parse_gh_scopes(out) == {"gist", "read:org", "repo", "workflow"}
    assert parse_gh_scopes("Logged in") is None


def test_check_gh_scopes_and_login():
    full = make_runner(
        {
            ("gh", "auth", "status", "--hostname", "github.com"): ok_proc(
                [], stderr="Token scopes: 'repo', 'read:org', 'workflow'"
            )
        }
    )
    partial = make_runner(
        {
            ("gh", "auth", "status", "--hostname", "github.com"): ok_proc(
                [], stderr="Token scopes: 'repo'"
            )
        }
    )
    logged_out = make_runner(
        {
            ("gh", "auth", "status", "--hostname", "github.com"): fail_proc(
                [], stderr="not logged in"
            )
        }
    )
    assert check_gh(full, all_present).status is Status.OK
    warn = check_gh(partial, all_present)
    assert warn.status is Status.WARN
    assert "read:org" in warn.detail and "workflow" in warn.detail
    assert check_gh(logged_out, all_present).status is Status.FAIL

    repeated = make_runner(
        {
            ("gh", "auth", "status", "--hostname", "github.com"): fail_proc(
                [], stderr="To log in, run: gh auth login"
            )
        }
    )
    res = check_gh(repeated, all_present)
    assert res.detail.count("gh auth login") == 1


def test_check_ssh_offline_and_failure(tmp_path):
    run_fail = make_runner(
        {("git", "push", "--dry-run"): fail_proc([], stderr="Permission denied")}
    )
    assert (
        check_ssh(tmp_path, run_fail, all_present, offline=True).status is Status.SKIP
    )
    assert (
        check_ssh(tmp_path, run_fail, all_present, offline=False).status is Status.FAIL
    )
    assert (
        check_ssh(tmp_path, make_runner({}), all_present, offline=False).status
        is Status.OK
    )


def test_check_claude_plugin_states():
    def with_plugins(plugins: list[dict]):
        return make_runner(
            {("claude", "plugin", "list", "--json"): ok_proc([], json.dumps(plugins))}
        )

    assert check_claude_plugin(with_plugins([]), lambda _: None).status is Status.SKIP
    assert check_claude_plugin(with_plugins([]), all_present).status is Status.WARN
    disabled = [{"id": PLUGIN, "version": "0.1.1", "enabled": False}]
    assert (
        check_claude_plugin(
            with_plugins(disabled), all_present, local_version="0.1.1"
        ).status
        is Status.WARN
    )
    stale = [{"id": PLUGIN, "version": "0.1.0", "enabled": True}]
    assert (
        check_claude_plugin(
            with_plugins(stale), all_present, local_version="0.1.1"
        ).status
        is Status.WARN
    )
    current = [{"id": PLUGIN, "version": "0.1.1", "enabled": True}]
    assert (
        check_claude_plugin(
            with_plugins(current), all_present, local_version="0.1.1"
        ).status
        is Status.OK
    )


def test_check_workspace(tmp_path):
    source = tmp_path / "source.md"
    source.write_text("# shared\n", encoding="utf-8")
    root = tmp_path / "repos"
    root.mkdir()
    assert check_workspace(root, source=source).status is Status.WARN
    (root / "CLAUDE.md").write_text("stale\n", encoding="utf-8")
    assert check_workspace(root, source=source).status is Status.WARN
    (root / "CLAUDE.md").write_text(render_workspace_claude(source), encoding="utf-8")
    assert check_workspace(root, source=source).status is Status.OK


def test_run_checks_and_render(tmp_path):
    source = tmp_path / "source.md"
    source.write_text("# shared\n", encoding="utf-8")
    root = tmp_path / "repos"
    (root / "alpha" / ".git").mkdir(parents=True)
    (root / "CLAUDE.md").write_text(render_workspace_claude(source), encoding="utf-8")

    run = make_runner(
        {
            ("git", "--version"): ok_proc([], "git version 2.43.0"),
            ("uv", "--version"): ok_proc([], "uv 0.13.1"),
            ("gh", "auth", "status", "--hostname", "github.com"): ok_proc(
                [], stderr="Token scopes: 'repo', 'read:org', 'workflow'"
            ),
            ("claude", "plugin", "list", "--json"): ok_proc(
                [], json.dumps([{"id": PLUGIN, "version": "0.1.1", "enabled": True}])
            ),
        }
    )
    results = run_checks(
        root,
        repo_root=root / "alpha",
        offline=True,
        run=run,
        which=all_present,
        source=source,
        local_version="0.1.1",
    )
    assert all(r.status is not Status.FAIL for r in results)
    text = render_report(results)
    assert "git" in text and "workspace" in text
    data = json.loads(render_json(results))
    assert data["ok"] is True


def test_main_rejects_missing_root(tmp_path):
    assert main(["--root", str(tmp_path / "missing")]) == 2
