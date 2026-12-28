from collections.abc import Sequence
from pathlib import Path

from repo_tools.sync_check import run_sync_check


def record_runner(codes: dict[str, int] | None = None):
    calls: list[tuple[str, list[str]]] = []
    exit_codes = codes or {}

    def runner(module: str, args: Sequence[str]) -> int:
        calls.append((module, list(args)))
        return exit_codes.get(module, 0)

    return calls, runner


def test_sync_check_yes_runs_all_steps(tmp_path: Path):
    calls, runner = record_runner()
    out: list[str] = []
    steps, code = run_sync_check(
        tmp_path,
        yes=True,
        ci=True,
        uv_sync=True,
        autostash=True,
        runner=runner,
        which=lambda _: "/usr/bin/gh",
        out=out.append,
    )
    assert code == 0
    assert calls == [
        ("clone_repos", ["--root", str(tmp_path), "--uv-sync"]),
        ("repo_status", ["--fetch", "--root", str(tmp_path), "--ci"]),
        (
            "sync_repos",
            [
                "--root",
                str(tmp_path),
                "--no-fetch",
                "--yes",
                "--uv-sync",
                "--autostash",
            ],
        ),
        ("install_workspace", ["--update", "--root", str(tmp_path)]),
    ]
    assert [s.state for s in steps] == ["ok", "ok", "ok", "ok"]


def test_sync_check_skips_clone_without_gh_and_skips_sync_non_interactive(
    tmp_path: Path,
):
    calls, runner = record_runner()
    out: list[str] = []
    steps, code = run_sync_check(
        tmp_path,
        interactive=False,
        runner=runner,
        which=lambda _: None,
        out=out.append,
    )
    assert code == 0
    assert [name for name, _ in calls] == ["repo_status", "install_workspace"]
    assert [s.state for s in steps] == ["skip", "ok", "skip", "ok"]
    assert "No interactive terminal" in "".join(out)


def test_sync_check_prompts_when_interactive(tmp_path: Path):
    calls, runner = record_runner()
    steps, code = run_sync_check(
        tmp_path,
        interactive=True,
        runner=runner,
        which=lambda _: "/usr/bin/gh",
        ask=lambda _: "y",
        out=lambda _: None,
    )
    assert code == 0
    assert [name for name, _ in calls] == [
        "clone_repos",
        "repo_status",
        "sync_repos",
        "install_workspace",
    ]
    assert all(s.state == "ok" for s in steps)


def test_sync_check_status_exit_1_is_ok_exit_2_is_fail(tmp_path: Path):
    _, runner_one = record_runner({"repo_status": 1})
    steps_one, code_one = run_sync_check(
        tmp_path, runner=runner_one, which=lambda _: None, out=lambda _: None
    )
    assert code_one == 0
    assert steps_one[1].state == "ok"

    errs: list[str] = []
    _, runner_two = record_runner({"repo_status": 2})
    steps_two, _ = run_sync_check(
        tmp_path,
        runner=runner_two,
        which=lambda _: None,
        out=lambda _: None,
        err=errs.append,
    )
    assert steps_two[1].state == "fail"
    assert "warning:" in "".join(errs)


def test_sync_check_exits_with_install_workspace_code(tmp_path: Path):
    _, runner = record_runner({"clone_repos": 1, "install_workspace": 2})
    steps, code = run_sync_check(
        tmp_path,
        runner=runner,
        which=lambda _: "/usr/bin/gh",
        out=lambda _: None,
    )
    assert code == 2
    assert steps[0].state == "skip"
    assert steps[3].state == "fail"
