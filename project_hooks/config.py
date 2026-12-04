"""Reads the `hooks:` block of the project's `.hermes/config.yaml`."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

logger = logging.getLogger(__name__)

CONFIG_RELATIVE = Path(".hermes") / "config.yaml"
SUPPORTED_EVENTS = (
    "pre_tool_call",
    "post_tool_call",
    "pre_llm_call",
    "post_llm_call",
    "on_session_start",
    "on_session_end",
)
BLOCKING_EVENTS = frozenset({"pre_tool_call"})
TOOL_EVENTS = frozenset({"pre_tool_call", "post_tool_call"})
DEFAULT_TIMEOUT_SECONDS = 20
MAX_TIMEOUT_SECONDS = 300


@dataclass(frozen=True)
class HookSpec:
    project: Path
    event: str
    command: str
    matcher: re.Pattern[str] | None
    timeout: int
    fail_closed: bool

    def matches_tool(self, tool_name: object) -> bool:
        if self.matcher is None:
            return True
        return isinstance(tool_name, str) and self.matcher.search(tool_name) is not None


_cache: dict[Path, tuple[int, list[HookSpec]]] = {}


def find_project_root(start: Path, profile_home: Path) -> Path | None:
    """Nearest directory at or above `start` with a `.hermes/config.yaml`, other than the profile's own."""
    profile_config = (profile_home / "config.yaml").resolve()
    return next(
        (
            directory
            for directory in (start, *start.parents)
            if (directory / CONFIG_RELATIVE).is_file()
            and (directory / CONFIG_RELATIVE).resolve() != profile_config
        ),
        None,
    )


def load_hooks(project: Path) -> list[HookSpec]:
    config_path = project / CONFIG_RELATIVE
    mtime = config_path.stat().st_mtime_ns
    cached = _cache.get(project)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    specs = _parse_file(project, config_path)
    _cache[project] = (mtime, specs)
    return specs


def _parse_file(project: Path, config_path: Path) -> list[HookSpec]:
    try:
        raw = YAML(typ="safe").load(config_path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as error:
        logger.warning("project-hooks: cannot read %s: %s", config_path, error)
        return []
    hooks = raw.get("hooks") if isinstance(raw, dict) else None
    if not isinstance(hooks, dict):
        return []
    return [spec for event, entries in hooks.items() for spec in _parse_event(project, str(event), entries)]


def _parse_event(project: Path, event: str, entries: Any) -> list[HookSpec]:
    if event not in SUPPORTED_EVENTS:
        logger.warning("project-hooks: unsupported event %r in %s, ignored", event, project / CONFIG_RELATIVE)
        return []
    if not isinstance(entries, list):
        logger.warning("project-hooks: hooks.%s must be a list, ignored", event)
        return []
    return [spec for entry in entries if (spec := _parse_entry(project, event, entry)) is not None]


def _parse_entry(project: Path, event: str, entry: Any) -> HookSpec | None:
    command = entry.get("command") if isinstance(entry, dict) else None
    if not isinstance(command, str) or not command.strip():
        logger.warning("project-hooks: hooks.%s entry needs a non-empty 'command', ignored", event)
        return None
    matcher, valid = _parse_matcher(event, entry.get("matcher"))
    if not valid:
        return None
    return HookSpec(
        project=project,
        event=event,
        command=command.strip(),
        matcher=matcher,
        timeout=_parse_timeout(entry.get("timeout")),
        fail_closed=_parse_fail_closed(event, entry),
    )


def _parse_matcher(event: str, raw: Any) -> tuple[re.Pattern[str] | None, bool]:
    """The pattern (None for no matcher) and whether the entry is still valid."""
    if raw is None:
        return None, True
    if event not in TOOL_EVENTS or not isinstance(raw, str):
        logger.warning("project-hooks: matcher only applies to tool events as a string, ignored on %s", event)
        return None, True
    try:
        return re.compile(raw), True
    except re.error as error:
        logger.warning("project-hooks: invalid matcher %r (%s), hook dropped", raw, error)
        return None, False


def _parse_timeout(raw: Any) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        return DEFAULT_TIMEOUT_SECONDS
    return min(raw, MAX_TIMEOUT_SECONDS)


def _parse_fail_closed(event: str, entry: dict[str, Any]) -> bool:
    value = entry.get("fail_closed", entry.get("failClosed", False))
    return value is True and event in BLOCKING_EVENTS
