import argparse
import subprocess

import pytest

from repo_tools.cli import (
    BOLD,
    RED,
    last_line,
    make_painter,
    non_negative_int,
    positive_int,
    should_color,
)


def test_make_painter_wraps_only_when_enabled():
    plain = make_painter(False)
    colored = make_painter(True)
    assert plain("hi", RED) == "hi"
    assert colored("hi", None) == "hi"
    assert colored("hi", BOLD) == "\033[1mhi\033[0m"


def test_should_color_respects_tty_json_and_no_color(monkeypatch):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert should_color() is True
    assert should_color(as_json=True) is False
    monkeypatch.setenv("NO_COLOR", "")
    assert should_color() is True  # empty NO_COLOR does not disable colour
    monkeypatch.setenv("NO_COLOR", "1")
    assert should_color() is False
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr("sys.stdout.isatty", lambda: False)
    assert should_color() is False


def test_last_line_prefers_stderr_then_stdout_then_exit_code():
    p1 = subprocess.CompletedProcess([], 1, "out\n", "first\nsecond\n")
    p2 = subprocess.CompletedProcess([], 2, "only out\n", "")
    p3 = subprocess.CompletedProcess([], 7, "", "  \n")
    assert last_line(p1) == "second"
    assert last_line(p2) == "only out"
    assert last_line(p3) == "exit status 7"


def test_integer_validators():
    assert positive_int("1") == 1
    assert non_negative_int("0") == 0
    with pytest.raises(argparse.ArgumentTypeError):
        positive_int("0")
    with pytest.raises(argparse.ArgumentTypeError):
        non_negative_int("-1")
