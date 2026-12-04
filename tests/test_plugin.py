"""The plugin is loaded the way Hermes does it: `__init__.py` as a package with its own search path."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parent.parent


class FakeContext:
    def __init__(self) -> None:
        self.hooks: dict[str, Callable[..., Any]] = {}
        self.cli_commands: list[tuple[Any, ...]] = []

    def register_hook(self, name: str, callback: Callable[..., Any]) -> None:
        self.hooks[name] = callback

    def register_cli_command(self, *args: Any, **kwargs: Any) -> None:
        self.cli_commands.append((args, kwargs))


def load_like_hermes() -> Any:
    spec = importlib.util.spec_from_file_location(
        "hermes_plugins_project_hooks", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_register_wires_hooks_and_cli() -> None:
    context = FakeContext()
    load_like_hermes().register(context)
    assert set(context.hooks) == {
        "pre_tool_call",
        "post_tool_call",
        "pre_llm_call",
        "post_llm_call",
        "on_session_start",
        "on_session_end",
    }
    assert context.cli_commands[0][0][0] == "project-hooks"


def test_manifest_lists_the_registered_hooks() -> None:
    manifest = YAML(typ="safe").load((ROOT / "plugin.yaml").read_text(encoding="utf-8"))
    context = FakeContext()
    load_like_hermes().register(context)
    assert manifest["name"] == "project-hooks"
    assert set(manifest["provides_hooks"]) == set(context.hooks)
