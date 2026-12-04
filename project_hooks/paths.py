"""Where Hermes keeps its profile and which directory the agent works in."""

from __future__ import annotations

import os
from pathlib import Path


def hermes_home() -> Path:
    try:
        from hermes_constants import get_hermes_home  # noqa: PLC0415 - exists only inside Hermes
    except ImportError:
        return Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
    return Path(get_hermes_home())


def agent_cwd() -> Path:
    try:
        from agent.runtime_cwd import resolve_agent_cwd  # noqa: PLC0415 - exists only inside Hermes
    except ImportError:
        return Path.cwd()
    return Path(resolve_agent_cwd())
