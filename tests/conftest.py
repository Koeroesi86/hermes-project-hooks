from __future__ import annotations

import shlex
import sys
import textwrap
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from project_hooks import config, dispatch

WriteHooks = Callable[[str], Path]


@pytest.fixture(autouse=True)
def hermes_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "hermes-home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    return home


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    config._cache.clear()
    dispatch._warned.clear()
    yield
    config._cache.clear()
    dispatch._warned.clear()


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    (root / ".hermes").mkdir(parents=True)
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def write_config(project: Path) -> WriteHooks:
    def write(yaml_text: str) -> Path:
        path = project / ".hermes" / "config.yaml"
        path.write_text(textwrap.dedent(yaml_text), encoding="utf-8")
        return project

    return write


@pytest.fixture
def script(project: Path) -> Callable[[str, str], str]:
    """Writes a Python script into the project and returns the command that runs it."""

    def write(name: str, body: str) -> str:
        path = project / name
        path.write_text(textwrap.dedent(body), encoding="utf-8")
        return f"{shlex.quote(sys.executable)} {shlex.quote(name)}"

    return write
