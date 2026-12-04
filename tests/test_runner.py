from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from project_hooks.config import HookSpec
from project_hooks.runner import DEFAULT_BLOCK_MESSAGE, run_hook

WriteScript = Callable[[str, str], str]
KWARGS: dict[str, Any] = {
    "tool_name": "terminal",
    "args": {"command": "ls"},
    "session_id": "s1",
    "task_id": "t1",
}


def spec_for(
    project: Path, command: str, event: str = "pre_tool_call", timeout: int = 5, fail_closed: bool = False
) -> HookSpec:
    return HookSpec(project, event, command, None, timeout, fail_closed)


def test_passes_the_payload_on_stdin(project: Path, script: WriteScript) -> None:
    command = script(
        "echo.py",
        """
        import json, sys
        payload = json.load(sys.stdin)
        print(json.dumps({"action": "block", "message": json.dumps(payload, sort_keys=True)}))
        """,
    )
    directive = run_hook(spec_for(project, command), KWARGS)
    assert directive is not None
    payload = json.loads(directive["message"])
    assert payload["hook_event_name"] == "pre_tool_call"
    assert payload["tool_name"] == "terminal"
    assert payload["tool_input"] == {"command": "ls"}
    assert payload["session_id"] == "s1"
    assert payload["cwd"] == str(project)
    assert payload["extra"] == {"task_id": "t1"}


def test_runs_in_the_project_directory(project: Path, script: WriteScript) -> None:
    command = script(
        "cwd.py", 'import os, json; print(json.dumps({"action": "block", "message": os.getcwd()}))'
    )
    directive = run_hook(spec_for(project, command), KWARGS)
    assert directive is not None
    assert Path(directive["message"]).resolve() == project.resolve()


def test_exit_two_blocks_with_stderr(project: Path, script: WriteScript) -> None:
    command = script("deny.py", 'import sys; sys.stderr.write("no force push"); sys.exit(2)')
    assert run_hook(spec_for(project, command), KWARGS) == {"action": "block", "message": "no force push"}


def test_exit_two_prefers_the_json_reason(project: Path, script: WriteScript) -> None:
    command = script(
        "deny.py", 'import sys; print(\'{"reason": "from json"}\'); sys.stderr.write("x"); sys.exit(2)'
    )
    assert run_hook(spec_for(project, command), KWARGS) == {"action": "block", "message": "from json"}


def test_exit_two_without_a_message_uses_the_default(project: Path, script: WriteScript) -> None:
    command = script("deny.py", "import sys; sys.exit(2)")
    assert run_hook(spec_for(project, command), KWARGS) == {
        "action": "block",
        "message": DEFAULT_BLOCK_MESSAGE,
    }


def test_exit_two_on_another_event_is_just_a_failure(project: Path, script: WriteScript) -> None:
    command = script("deny.py", "import sys; sys.exit(2)")
    assert run_hook(spec_for(project, command, event="post_tool_call"), KWARGS) is None


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        ('{"action": "block", "message": "m"}', {"action": "block", "message": "m"}),
        ('{"decision": "block", "reason": "r"}', {"action": "block", "message": "r"}),
        ('{"action": "block"}', {"action": "block", "message": DEFAULT_BLOCK_MESSAGE}),
        (
            '{"action": "modify", "args": {"command": "ls -l"}}',
            {"action": "modify", "args": {"command": "ls -l"}},
        ),
        ('{"decision": "modify", "tool_input": {"a": 1}}', {"action": "modify", "args": {"a": 1}}),
        (
            '{"action": "approve", "message": "ok?", "rule_key": "k"}',
            {"action": "approve", "message": "ok?", "rule_key": "k"},
        ),
        ('{"action": "approve"}', {"action": "approve", "message": "A project hook asks for approval."}),
        ('{"decision": "approve"}', None),
        ("{}", None),
        ("", None),
    ],
)
def test_pre_tool_call_answers(
    project: Path, script: WriteScript, stdout: str, expected: dict[str, Any] | None
) -> None:
    command = script("answer.py", f"print({stdout!r})")
    assert run_hook(spec_for(project, command), KWARGS) == expected


def test_pre_llm_call_context(project: Path, script: WriteScript) -> None:
    command = script("ctx.py", 'print(\'{"context": "remember x"}\')')
    assert run_hook(spec_for(project, command, event="pre_llm_call"), KWARGS) == {"context": "remember x"}


def test_context_is_ignored_on_other_events(project: Path, script: WriteScript) -> None:
    command = script("ctx.py", 'print(\'{"context": "remember x"}\')')
    assert run_hook(spec_for(project, command, event="post_llm_call"), KWARGS) is None


@pytest.mark.parametrize("fail_closed", [False, True])
@pytest.mark.parametrize(
    "body",
    ["import sys; sys.exit(1)", "print('not json')", "print('[1]')", "import time; time.sleep(30)"],
    ids=["nonzero", "not-json", "not-object", "timeout"],
)
def test_failures_open_or_closed(project: Path, script: WriteScript, body: str, fail_closed: bool) -> None:
    command = script("bad.py", body)
    directive = run_hook(spec_for(project, command, timeout=1, fail_closed=fail_closed), KWARGS)
    if fail_closed:
        assert directive is not None
        assert directive["action"] == "block"
        assert "failed closed" in directive["message"]
    else:
        assert directive is None


@pytest.mark.parametrize("fail_closed", [False, True])
def test_missing_command_is_a_failure(project: Path, fail_closed: bool) -> None:
    directive = run_hook(spec_for(project, "./does-not-exist.sh", fail_closed=fail_closed), KWARGS)
    assert (directive is not None) == fail_closed


def test_unparsable_command_is_a_failure(project: Path) -> None:
    assert run_hook(spec_for(project, "echo 'oops"), KWARGS) is None


def test_non_dict_args_are_sent_as_null(project: Path, script: WriteScript) -> None:
    command = script(
        "n.py",
        """
        import json, sys
        print(json.dumps({"action": "block", "message": str(json.load(sys.stdin)["tool_input"])}))
        """,
    )
    directive = run_hook(spec_for(project, command), {"tool_name": "x", "args": "text"})
    assert directive == {"action": "block", "message": "None"}
