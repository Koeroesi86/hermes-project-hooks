"""Runs one hook command and turns its answer into a Hermes directive.

The wire protocol is the one of Hermes shell hooks and Claude Code hooks: a JSON payload on stdin,
exit code 2 on a `pre_tool_call` to block, or a JSON object on stdout.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import signal
import subprocess
from dataclasses import dataclass
from typing import Any

from .config import BLOCKING_EVENTS, HookSpec

logger = logging.getLogger(__name__)

DEFAULT_BLOCK_MESSAGE = "Blocked by project hook."
APPROVAL_MESSAGE = "A project hook asks for approval."
STDERR_LIMIT = 400
Directive = dict[str, Any]


@dataclass(frozen=True)
class Completed:
    returncode: int
    stdout: str
    stderr: str


def run_hook(spec: HookSpec, kwargs: dict[str, Any]) -> Directive | None:
    completed = _spawn(spec, _payload(spec, kwargs))
    if completed is None:
        return _failure(spec, "the command did not run to completion")
    return _interpret(spec, completed)


def _payload(spec: HookSpec, kwargs: dict[str, Any]) -> str:
    args = kwargs.get("args")
    extra = {key: value for key, value in kwargs.items() if key not in {"tool_name", "args", "session_id"}}
    return json.dumps(
        {
            "hook_event_name": spec.event,
            "tool_name": kwargs.get("tool_name"),
            "tool_input": args if isinstance(args, dict) else None,
            "session_id": kwargs.get("session_id") or "",
            "cwd": str(spec.project),
            "extra": extra,
        },
        ensure_ascii=False,
        default=str,
    )


def _spawn(spec: HookSpec, payload: str) -> Completed | None:
    try:
        argv = shlex.split(os.path.expanduser(spec.command))
        process = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=spec.project,
            shell=False,
            start_new_session=True,
        )
    except (OSError, ValueError) as error:
        logger.warning("project-hooks: cannot start %r: %s", spec.command, error)
        return None
    try:
        stdout, stderr = process.communicate(payload, timeout=spec.timeout)
    except subprocess.TimeoutExpired:
        _kill(process)
        process.communicate()
        logger.warning("project-hooks: %r timed out after %ss", spec.command, spec.timeout)
        return None
    return Completed(process.returncode, stdout, stderr)


def _kill(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, AttributeError):
        process.kill()


def _failure(spec: HookSpec, reason: str) -> Directive | None:
    logger.warning("project-hooks: %s: %s", spec.command, reason)
    if not spec.fail_closed:
        return None
    return {"action": "block", "message": f"Project hook failed closed: {spec.command} ({reason})"}


def _interpret(spec: HookSpec, completed: Completed) -> Directive | None:
    if spec.event in BLOCKING_EVENTS and completed.returncode == 2:
        return {"action": "block", "message": _block_message(completed)}
    if completed.returncode != 0:
        return _failure(spec, f"exit code {completed.returncode}")
    stdout = completed.stdout.strip()
    if not stdout:
        return None
    data = _json_object(stdout)
    if data is None:
        return _failure(spec, "stdout is not a JSON object")
    return _directive(spec.event, data)


def _json_object(text: str) -> dict[str, Any] | None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _block_message(completed: Completed) -> str:
    data = _json_object(completed.stdout.strip()) or {}
    candidates = [data.get("reason"), data.get("message"), completed.stderr.strip()[:STDERR_LIMIT]]
    return next((value for value in candidates if isinstance(value, str) and value), DEFAULT_BLOCK_MESSAGE)


def _directive(event: str, data: dict[str, Any]) -> Directive | None:
    if event == "pre_tool_call":
        return _pre_tool_directive(data)
    context = data.get("context")
    if event == "pre_llm_call" and isinstance(context, str) and context:
        return {"context": context}
    return None


def _pre_tool_directive(data: dict[str, Any]) -> Directive | None:
    if data.get("action") == "block" or data.get("decision") == "block":
        return {"action": "block", "message": _first_text(data.get("message"), data.get("reason"))}
    modified = data.get("args") if data.get("action") == "modify" else None
    modified = modified or (data.get("tool_input") if data.get("decision") == "modify" else None)
    if isinstance(modified, dict):
        return {"action": "modify", "args": modified}
    if data.get("action") == "approve":
        rule_key = data.get("rule_key")
        return {
            "action": "approve",
            "message": _first_text(data.get("message"), fallback=APPROVAL_MESSAGE),
            **({"rule_key": rule_key} if isinstance(rule_key, str) and rule_key else {}),
        }
    return None


def _first_text(*values: Any, fallback: str = DEFAULT_BLOCK_MESSAGE) -> str:
    return next((value for value in values if isinstance(value, str) and value), fallback)
