"""`hermes project-hooks list|approve|revoke` for the project of the current directory."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import HookSpec, find_project_root, load_hooks
from .consent import approve as record_approval
from .consent import is_approved
from .consent import revoke as drop_approvals
from .paths import hermes_home


def setup(parser: argparse.ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="project_hooks_command", required=True)
    commands.add_parser("list", help="Show the project hooks and whether each is approved")
    approve = commands.add_parser("approve", help="Approve the project hooks as they are now")
    approve.add_argument("--yes", action="store_true", help="Do not ask for confirmation")
    revoke = commands.add_parser("revoke", help="Revoke the approvals of this project")
    revoke.add_argument("hook_command", metavar="command", nargs="?", help="Only this hook command")


def run(args: argparse.Namespace) -> int:
    project = find_project_root(Path.cwd(), hermes_home())
    if project is None:
        print("No .hermes/config.yaml with project hooks found from here upwards.")
        return 1
    handlers = {"list": _list, "approve": _approve, "revoke": _revoke}
    return handlers[args.project_hooks_command](project, args)


def _list(project: Path, _args: argparse.Namespace) -> int:
    specs = load_hooks(project)
    print(f"Project: {project}")
    print("\n".join(f"  [{_state(spec)}] {spec.event}: {spec.command}" for spec in specs) or "  (no hooks)")
    return 0


def _state(spec: HookSpec) -> str:
    return "approved" if is_approved(spec) else "NOT APPROVED"


def _approve(project: Path, args: argparse.Namespace) -> int:
    specs = load_hooks(project)
    if not specs:
        print("No hooks to approve.")
        return 1
    print(f"Hooks run commands of {project} with your full user credentials:")
    print("\n".join(f"  {spec.event}: {spec.command}" for spec in specs))
    if not args.yes and not _confirmed():
        print("Nothing approved.")
        return 1
    record_approval(specs)
    print(f"Approved {len(specs)} hook(s). A change to a command or to a script of the project asks again.")
    return 0


def _confirmed() -> bool:
    if not sys.stdin.isatty():
        print("Not a terminal: pass --yes to approve.")
        return False
    return input("Approve these hooks? [y/N]: ").strip().lower() in {"y", "yes"}


def _revoke(project: Path, args: argparse.Namespace) -> int:
    print(f"Revoked {drop_approvals(project, args.hook_command)} approval(s).")
    return 0
