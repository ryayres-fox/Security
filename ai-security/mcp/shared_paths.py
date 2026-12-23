"""Puts the parts this folder shares with its neighbours on the import path.

The tool gate, the strict JSON reader, the rate meter and the help-desk reset
filter are used as they are. There are no copies.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent

for _folder in ("prompt-injection", "gateway", "assessment/examples/helpdesk-agent"):
    _path = str(_HERE.parent / _folder)
    if _path not in sys.path:
        sys.path.append(_path)
