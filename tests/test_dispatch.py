from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from project_hooks import dispatch
from project_hooks.config import load_hooks
from project_hooks.consent import approve
from project_hooks.dispatch import make_callback, merge

WriteHooks = Callable[[str], Path]
WriteScript = Callable[[str, str], str]
BLOCK = {"action": "block", "message": "b"}


def configure(
    project: Path, write_config: WriteHooks, script: WriteScript, body: str, matcher: str = ""
) -> None:
    command = script("hook.py", body)
    extra = f"\n      matcher: '{matcher}'" if matcher else ""
    write_config(f'hooks:\n  pre_tool_call:\n    - command: "{command}"{extra}\n')


def test_unapproved_hook_does_not_run(
    project: Path, write_config: WriteHooks, script: WriteScript, caplog: pytest.LogCaptureFixture
) -> None:
    configure(project, write_config, script, "import sys; sys.exit(2)")
    with caplog.at_level(logging.WARNING):
        assert make_callback("pre_tool_call")(tool_name="terminal", args={}) is None
        make_callback("pre_tool_call")(tool_name="terminal", args={})
    assert [record.getMessage().count("not approved") for record in caplog.records] == [1]


def test_approved_hook_blocks(project: Path, write_config: WriteHooks, script: WriteScript) -> None:
    configure(project, write_config, script, 'import sys; sys.stderr.write("stop"); sys.exit(2)')
    approve(load_hooks(project))
    assert make_callback("pre_tool_call")(tool_name="terminal", args={}) == {
        "action": "block",
        "message": "stop",
    }


def test_approval_is_lost_when_the_script_changes(
    project: Path, write_config: WriteHooks, script: WriteScript
) -> None:
    configure(project, write_config, script, "import sys; sys.exit(2)")
    approve(load_hooks(project))
    (project / "hook.py").write_text("import sys; sys.exit(2)  # edited", encoding="utf-8")
    assert make_callback("pre_tool_call")(tool_name="terminal", args={}) is None


def test_matcher_limits_the_tools(project: Path, write_config: WriteHooks, script: WriteScript) -> None:
    configure(project, write_config, script, "import sys; sys.exit(2)", matcher="^terminal$")
    approve(load_hooks(project))
    callback = make_callback("pre_tool_call")
    assert callback(tool_name="read_file", args={}) is None
    assert callback(tool_name="terminal", args={}) is not None


def test_only_the_event_of_the_callback_runs(
    project: Path, write_config: WriteHooks, script: WriteScript
) -> None:
    configure(project, write_config, script, "import sys; sys.exit(2)")
    approve(load_hooks(project))
    assert make_callback("post_tool_call")(tool_name="terminal", args={}) is None


def test_outside_a_project_nothing_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert make_callback("pre_tool_call")(tool_name="terminal", args={}) is None


def test_a_crash_in_the_plugin_does_not_break_the_agent(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def boom(*_: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(dispatch, "find_project_root", boom)
    with caplog.at_level(logging.ERROR):
        assert make_callback("pre_tool_call")(tool_name="terminal", args={}) is None
    assert "failed, continuing" in caplog.text


def test_merge_orders_block_before_approve_before_modify() -> None:
    approval = {"action": "approve", "message": "a"}
    modify = {"action": "modify", "args": {"x": 1}}
    assert merge("pre_tool_call", [modify, approval, BLOCK]) == BLOCK
    assert merge("pre_tool_call", [modify, approval]) == approval
    assert merge("pre_tool_call", [None, modify, {"action": "modify", "args": {"y": 2}}]) == {
        "action": "modify",
        "args": {"x": 1, "y": 2},
    }
    assert merge("pre_tool_call", [None, None]) is None


def test_merge_joins_llm_context() -> None:
    assert merge("pre_llm_call", [{"context": "a"}, None, {"context": "b"}]) == {"context": "a\n\nb"}
    assert merge("post_llm_call", [{"context": "a"}]) is None
