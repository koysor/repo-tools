"""Checks on the instruction files, skills and agents committed to this repo."""

import re

import pytest

from repo_tools.cli import REPO_ROOT

DEFINITIONS = [
    *sorted(REPO_ROOT.glob("skills/*/SKILL.md")),
    *sorted(REPO_ROOT.glob("agents/*.md")),
]


def _read(path):
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def test_copilot_instructions_repeat_the_public_repo_rule():
    rule = next(
        line
        for line in _read("workspace/CLAUDE.md").splitlines()
        if line.startswith("**`repo-tools` is a public repo.")
    )
    assert rule in _read(".github/copilot-instructions.md")


@pytest.mark.parametrize(
    "path", DEFINITIONS, ids=lambda p: p.relative_to(REPO_ROOT).as_posix()
)
def test_frontmatter_names_and_describes(path):
    match = re.match(r"---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    assert match, "no frontmatter"
    fields = dict(line.split(":", 1) for line in match[1].splitlines() if ":" in line)
    expected = path.parent.name if path.name == "SKILL.md" else path.stem
    assert fields.get("name", "").strip() == expected
    assert fields.get("description", "").strip()
