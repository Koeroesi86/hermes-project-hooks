"""Approvals for project hooks, kept in the profile and keyed on the project, the event and a content hash."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shlex
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import HookSpec
from .paths import hermes_home

logger = logging.getLogger(__name__)

ALLOWLIST_NAME = "project-hooks-allowlist.json"
MAX_HASHED_FILES = 8


def allowlist_path() -> Path:
    return hermes_home() / ALLOWLIST_NAME


def fingerprint(spec: HookSpec) -> str:
    """Hash of the command string and of every file of the project the command names."""
    digest = hashlib.sha256(spec.command.encode("utf-8"))
    for script in _project_files(spec):
        digest.update(b"\0" + str(script.relative_to(spec.project.resolve())).encode("utf-8") + b"\0")
        digest.update(script.read_bytes())
    return digest.hexdigest()


def _project_files(spec: HookSpec) -> list[Path]:
    try:
        arguments = shlex.split(os.path.expanduser(spec.command))
    except ValueError:
        return []
    root = spec.project.resolve()
    resolved = [(root / argument).resolve() for argument in arguments]
    return [path for path in resolved if path.is_file() and path.is_relative_to(root)][:MAX_HASHED_FILES]


def is_approved(spec: HookSpec) -> bool:
    key = _entry_key(spec)
    current = fingerprint(spec)
    return any(_entry_key_of(entry) == key and entry.get("sha256") == current for entry in _read_approvals())


def approve(specs: list[HookSpec]) -> None:
    keys = {_entry_key(spec) for spec in specs}
    kept = [entry for entry in _read_approvals() if _entry_key_of(entry) not in keys]
    added = [
        {
            "project": str(spec.project.resolve()),
            "event": spec.event,
            "command": spec.command,
            "sha256": fingerprint(spec),
            "approved_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        for spec in specs
    ]
    _write_approvals(kept + added)


def revoke(project: Path, command: str | None = None) -> int:
    """Drop approvals of a project (or one command of it); returns how many were dropped."""
    root = str(project.resolve())
    entries = _read_approvals()
    kept = [
        entry
        for entry in entries
        if not (entry.get("project") == root and (command is None or entry.get("command") == command))
    ]
    _write_approvals(kept)
    return len(entries) - len(kept)


def _entry_key(spec: HookSpec) -> tuple[str, str, str]:
    return (str(spec.project.resolve()), spec.event, spec.command)


def _entry_key_of(entry: dict[str, Any]) -> tuple[str, str, str]:
    return (str(entry.get("project")), str(entry.get("event")), str(entry.get("command")))


def _read_approvals() -> list[dict[str, Any]]:
    path = allowlist_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError) as error:
        logger.warning("project-hooks: cannot read %s, treating every hook as unapproved: %s", path, error)
        return []
    approvals = data.get("approvals") if isinstance(data, dict) else None
    if not isinstance(approvals, list):
        return []
    return [entry for entry in approvals if isinstance(entry, dict)]


def _write_approvals(approvals: list[dict[str, Any]]) -> None:
    path = allowlist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{ALLOWLIST_NAME}.")
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump({"approvals": approvals}, handle, indent=2)
    os.replace(temporary, path)
