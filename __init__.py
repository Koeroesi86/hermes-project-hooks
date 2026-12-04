"""Hermes loads this file as the plugin; the code is in `project_hooks/`."""

import sys
from pathlib import Path

try:
    from .project_hooks.plugin import register
except ImportError:  # imported without a parent package (pytest, the Hermes validator)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from project_hooks.plugin import register

__all__ = ["register"]
