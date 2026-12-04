from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from project_hooks import cli
from project_hooks.config import load_hooks
from project_hooks.consent import is_approved

WriteHooks = Callable[[str], Path]


def parse(*argv: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    cli.setup(parser)
    return parser.parse_args(argv)


@pytest.fixture
def configured(project: Path, write_config: WriteHooks) -> Path:
    (project / "guard.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    write_config("hooks:\n  pre_tool_call:\n    - command: ./guard.sh\n")
    return project


def test_outside_a_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.run(parse("list")) == 1
    assert "No .hermes/config.yaml" in capsys.readouterr().out


def test_list_shows_the_approval(configured: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.run(parse("list")) == 0
    assert "[NOT APPROVED] pre_tool_call: ./guard.sh" in capsys.readouterr().out
    assert cli.run(parse("approve", "--yes")) == 0
    cli.run(parse("list"))
    assert "[approved] pre_tool_call: ./guard.sh" in capsys.readouterr().out


def test_list_without_hooks(
    project: Path, write_config: WriteHooks, capsys: pytest.CaptureFixture[str]
) -> None:
    write_config("hooks: {}\n")
    assert cli.run(parse("list")) == 0
    assert "(no hooks)" in capsys.readouterr().out


def test_approve_without_hooks(project: Path, write_config: WriteHooks) -> None:
    write_config("hooks: {}\n")
    assert cli.run(parse("approve", "--yes")) == 1


def test_approve_needs_a_terminal_or_yes(configured: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert cli.run(parse("approve")) == 1
    assert not is_approved(load_hooks(configured)[0])


@pytest.mark.parametrize(("answer", "code"), [("y", 0), ("YES", 0), ("", 1), ("n", 1)])
def test_approve_asks(configured: Path, monkeypatch: pytest.MonkeyPatch, answer: str, code: int) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: answer)
    assert cli.run(parse("approve")) == code
    assert is_approved(load_hooks(configured)[0]) == (code == 0)


def test_revoke(configured: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.run(parse("approve", "--yes"))
    capsys.readouterr()
    assert cli.run(parse("revoke")) == 0
    assert "Revoked 1 approval(s)." in capsys.readouterr().out
    assert not is_approved(load_hooks(configured)[0])


def test_revoke_keeps_the_command_of_the_host_parser() -> None:
    host = argparse.ArgumentParser()
    commands = host.add_subparsers(dest="command")
    cli.setup(commands.add_parser("project-hooks"))
    assert host.parse_args(["project-hooks", "revoke"]).command == "project-hooks"
    assert host.parse_args(["project-hooks", "revoke", "x.sh"]).command == "project-hooks"
