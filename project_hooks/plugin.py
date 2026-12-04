"""Hermes entry point."""

from __future__ import annotations

from typing import Any

from . import cli
from .config import SUPPORTED_EVENTS
from .dispatch import make_callback


def register(ctx: Any) -> None:
    for event in SUPPORTED_EVENTS:
        ctx.register_hook(event, make_callback(event))
    ctx.register_cli_command(
        "project-hooks",
        "Manage the hooks of the current project",
        cli.setup,
        cli.run,
        description="List, approve or revoke the hooks of the project's .hermes/config.yaml",
    )
