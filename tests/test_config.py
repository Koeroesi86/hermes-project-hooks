from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from project_hooks.config import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_TIMEOUT_SECONDS,
    find_project_root,
    load_hooks,
)

WriteHooks = Callable[[str], Path]


def test_finds_nearest_project_above_start(
    project: Path, write_config: WriteHooks, hermes_home: Path
) -> None:
    write_config("hooks: {}\n")
    nested = project / "a" / "b"
    nested.mkdir(parents=True)
    assert find_project_root(nested, hermes_home) == project


def test_returns_none_without_project_config(tmp_path: Path, hermes_home: Path) -> None:
    assert find_project_root(tmp_path, hermes_home) is None


def test_skips_the_profile_own_config(tmp_path: Path) -> None:
    profile = tmp_path / "home" / ".hermes"
    profile.mkdir(parents=True)
    (profile / "config.yaml").write_text("hooks: {}\n", encoding="utf-8")
    assert find_project_root(tmp_path / "home", profile) is None


def test_parses_entries(project: Path, write_config: WriteHooks) -> None:
    write_config(
        """
        hooks:
          pre_tool_call:
            - command: ./guard.sh
              matcher: "^terminal$"
              timeout: 5
              fail_closed: true
          on_session_start:
            - command: ./start.sh
        """
    )
    guard, start = load_hooks(project)
    assert (guard.event, guard.command, guard.timeout, guard.fail_closed) == (
        "pre_tool_call",
        "./guard.sh",
        5,
        True,
    )
    assert guard.matches_tool("terminal")
    assert not guard.matches_tool("read_file")
    assert not guard.matches_tool(None)
    assert (start.event, start.matcher, start.timeout) == ("on_session_start", None, DEFAULT_TIMEOUT_SECONDS)
    assert start.matches_tool("anything")


def test_accepts_camel_case_fail_closed(project: Path, write_config: WriteHooks) -> None:
    write_config("hooks:\n  pre_tool_call:\n    - {command: ./a, failClosed: true}\n")
    assert load_hooks(project)[0].fail_closed


def test_fail_closed_only_applies_to_pre_tool_call(project: Path, write_config: WriteHooks) -> None:
    write_config("hooks:\n  post_tool_call:\n    - {command: ./a, fail_closed: true}\n")
    assert not load_hooks(project)[0].fail_closed


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1000", MAX_TIMEOUT_SECONDS),
        ("0", DEFAULT_TIMEOUT_SECONDS),
        ("'x'", DEFAULT_TIMEOUT_SECONDS),
        ("true", DEFAULT_TIMEOUT_SECONDS),
    ],
)
def test_clamps_timeout(project: Path, write_config: WriteHooks, raw: str, expected: int) -> None:
    write_config(f"hooks:\n  pre_tool_call:\n    - {{command: ./a, timeout: {raw}}}\n")
    assert load_hooks(project)[0].timeout == expected


@pytest.mark.parametrize(
    "text",
    [
        "hooks:\n  nonsense:\n    - {command: ./a}\n",
        "hooks:\n  pre_tool_call: ./a\n",
        "hooks:\n  pre_tool_call:\n    - {command: '  '}\n",
        "hooks:\n  pre_tool_call:\n    - just-a-string\n",
        "hooks:\n  pre_tool_call:\n    - {command: ./a, matcher: '('}\n",
        "hooks: nope\n",
        "- not a mapping\n",
        "hooks: [unclosed\n",
    ],
)
def test_drops_invalid_entries(project: Path, write_config: WriteHooks, text: str) -> None:
    write_config(text)
    assert load_hooks(project) == []


def test_ignores_matcher_outside_tool_events(project: Path, write_config: WriteHooks) -> None:
    write_config("hooks:\n  on_session_end:\n    - {command: ./a, matcher: x}\n")
    assert load_hooks(project)[0].matcher is None


def test_reloads_when_the_file_changes(project: Path, write_config: WriteHooks) -> None:
    write_config("hooks:\n  pre_tool_call:\n    - {command: ./a}\n")
    assert [spec.command for spec in load_hooks(project)] == ["./a"]
    path = project / ".hermes" / "config.yaml"
    path.write_text("hooks:\n  pre_tool_call:\n    - {command: ./b}\n", encoding="utf-8")
    stat = path.stat()
    path.touch()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert [spec.command for spec in load_hooks(project)] == ["./b"]
