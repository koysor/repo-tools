"""Shared pyproject.toml parsing and uv helpers."""

import os
import re
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .cli import last_line

UV_SYNC_TIMEOUT = 300
UvRunner = Callable[[Path], str | None]

_REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def normalise_name(name: str) -> str:
    """Normalise a Python package/project name for comparison."""
    return re.sub(r"[-_.]+", "-", name).lower()


def read_pyproject(path: Path) -> dict[str, Any] | None:
    """The parsed pyproject.toml, or None if the repo has none.

    Raises ValueError when the file cannot be read or parsed.
    """
    file = path / "pyproject.toml"
    if not file.is_file():
        return None
    try:
        return tomllib.loads(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"cannot read pyproject.toml: {exc}") from exc


def dependency_names(pyproject: dict[str, Any]) -> set[str]:
    """Every package named in dependencies, optional-dependencies and groups."""
    project = pyproject.get("project", {})
    requirements: list[Any] = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        requirements += extra
    for group in pyproject.get("dependency-groups", {}).values():
        requirements += group  # {include-group = ...} entries are skipped below
    names = set()
    for requirement in requirements:
        if isinstance(requirement, str) and (
            match := _REQUIREMENT_NAME.match(requirement)
        ):
            names.add(normalise_name(match[1]))
    return names


def child_env() -> dict[str, str]:
    """Environment for uv in another repo.

    VIRTUAL_ENV is dropped: when this tool runs under `uv run` it points at
    repo-tools' own .venv, which uv would otherwise warn about in every repo.
    Colour is off because the output is captured.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("VIRTUAL_ENV", "FORCE_COLOR", "CLICOLOR_FORCE")
    }
    env["NO_COLOR"] = "1"
    return env


def run_uv_sync(path: Path, timeout: float = UV_SYNC_TIMEOUT) -> str | None:
    """Run `uv sync` in `path`; return None on success or the failure reason."""
    try:
        done = subprocess.run(
            ["uv", "sync"],  # noqa: S607 - uv is looked up on PATH on purpose
            cwd=path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            timeout=timeout,
            env=child_env(),
        )
    except subprocess.TimeoutExpired:
        return f"timed out after {timeout:g}s"
    except OSError as exc:
        return str(exc)
    if done.returncode == 0:
        return None
    return last_line(done)
