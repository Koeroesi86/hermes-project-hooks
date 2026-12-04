"""Finds the project hooks of an event, checks their approval, runs them and merges the answers."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from .config import HookSpec, find_project_root, load_hooks
from .consent import is_approved
from .paths import agent_cwd, hermes_home
from .runner import Directive, run_hook

logger = logging.getLogger(__name__)

_warned: set[tuple[str, str, str]] = set()
HookCallback = Callable[..., Directive | None]


def make_callback(event: str) -> HookCallback:
    def callback(**kwargs: Any) -> Directive | None:
        try:
            return dispatch(event, kwargs)
        except Exception:
            logger.exception("project-hooks: %s failed, continuing without project hooks", event)
            return None

    return callback


def dispatch(event: str, kwargs: dict[str, Any]) -> Directive | None:
    project = find_project_root(agent_cwd(), hermes_home())
    if project is None:
        return None
    specs = [
        spec
        for spec in load_hooks(project)
        if spec.event == event and spec.matches_tool(kwargs.get("tool_name"))
    ]
    runnable = [spec for spec in specs if _approved(spec)]
    return merge(event, [run_hook(spec, kwargs) for spec in runnable])


def _approved(spec: HookSpec) -> bool:
    if is_approved(spec):
        return True
    key = (str(spec.project), spec.event, spec.command)
    if key not in _warned:
        _warned.add(key)
        logger.warning(
            "project-hooks: %s hook %r in %s is not approved and was skipped; "
            "run `hermes project-hooks approve`",
            spec.event,
            spec.command,
            spec.project,
        )
    return False


def merge(event: str, directives: list[Directive | None]) -> Directive | None:
    found = [directive for directive in directives if directive is not None]
    blocked = next((d for d in found if d.get("action") == "block"), None)
    approval = next((d for d in found if d.get("action") == "approve"), None)
    modified = [d["args"] for d in found if d.get("action") == "modify"]
    contexts = [d["context"] for d in found if "context" in d]
    if blocked is not None:
        return blocked
    if approval is not None:
        return approval
    if modified:
        return {"action": "modify", "args": {key: value for args in modified for key, value in args.items()}}
    if contexts and event == "pre_llm_call":
        return {"context": "\n\n".join(contexts)}
    return None
