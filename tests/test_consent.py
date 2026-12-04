from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from project_hooks.config import HookSpec, load_hooks
from project_hooks.consent import allowlist_path, approve, fingerprint, is_approved, revoke

WriteHooks = Callable[[str], Path]
WriteScript = Callable[[str, str], str]


def one_hook(
    project: Path, write_config: WriteHooks, script: WriteScript, body: str = "print(1)"
) -> HookSpec:
    command = script("guard.py", body)
    write_config(f'hooks:\n  pre_tool_call:\n    - command: "{command}"\n')
    return load_hooks(project)[0]


def test_unknown_hook_is_not_approved(project: Path, write_config: WriteHooks, script: WriteScript) -> None:
    assert not is_approved(one_hook(project, write_config, script))


def test_approval_covers_the_hook(project: Path, write_config: WriteHooks, script: WriteScript) -> None:
    spec = one_hook(project, write_config, script)
    approve([spec])
    assert is_approved(spec)


def test_editing_the_script_asks_again(project: Path, write_config: WriteHooks, script: WriteScript) -> None:
    spec = one_hook(project, write_config, script)
    approve([spec])
    (project / "guard.py").write_text("print('changed')", encoding="utf-8")
    assert not is_approved(spec)


def test_changing_the_command_asks_again(
    project: Path, write_config: WriteHooks, script: WriteScript
) -> None:
    spec = one_hook(project, write_config, script)
    approve([spec])
    changed = HookSpec(
        spec.project, spec.event, spec.command + " --flag", None, spec.timeout, spec.fail_closed
    )
    assert not is_approved(changed)


def test_approval_is_per_project(
    project: Path, write_config: WriteHooks, script: WriteScript, tmp_path: Path
) -> None:
    spec = one_hook(project, write_config, script)
    approve([spec])
    other = tmp_path / "other"
    other.mkdir()
    (other / "guard.py").write_text("print(1)", encoding="utf-8")
    moved = HookSpec(other, spec.event, spec.command, None, spec.timeout, spec.fail_closed)
    assert not is_approved(moved)


def test_fingerprint_ignores_files_outside_the_project(project: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.py"
    outside.write_text("one", encoding="utf-8")
    spec = HookSpec(project, "pre_tool_call", f"python {outside}", None, 5, False)
    before = fingerprint(spec)
    outside.write_text("two", encoding="utf-8")
    assert fingerprint(spec) == before


def test_fingerprint_survives_an_unparsable_command(project: Path) -> None:
    spec = HookSpec(project, "pre_tool_call", "echo 'unterminated", None, 5, False)
    assert len(fingerprint(spec)) == 64


def test_approving_again_replaces_the_entry(
    project: Path, write_config: WriteHooks, script: WriteScript
) -> None:
    spec = one_hook(project, write_config, script)
    approve([spec])
    approve([spec])
    assert len(json.loads(allowlist_path().read_text(encoding="utf-8"))["approvals"]) == 1


def test_revoke_one_command_or_all(project: Path, write_config: WriteHooks, script: WriteScript) -> None:
    spec = one_hook(project, write_config, script)
    approve([spec])
    assert revoke(project, "something else") == 0
    assert revoke(project, spec.command) == 1
    approve([spec])
    assert revoke(project) == 1
    assert not is_approved(spec)


def test_corrupt_allowlist_approves_nothing(
    project: Path, write_config: WriteHooks, script: WriteScript
) -> None:
    spec = one_hook(project, write_config, script)
    allowlist_path().write_text("{not json", encoding="utf-8")
    assert not is_approved(spec)
    allowlist_path().write_text('{"approvals": "nope"}', encoding="utf-8")
    assert not is_approved(spec)


def test_allowlist_is_private(project: Path, write_config: WriteHooks, script: WriteScript) -> None:
    approve([one_hook(project, write_config, script)])
    assert allowlist_path().stat().st_mode & 0o077 == 0
