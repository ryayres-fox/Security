"""Puts the shared tool gate and the help-desk policy on the import path.

The gateway uses the gate in `../prompt-injection/` as it is. It has no copy.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent

for _folder in ("prompt-injection", "assessment/examples/helpdesk-agent"):
    _path = str(_HERE.parent / _folder)
    if _path not in sys.path:
        sys.path.append(_path)
