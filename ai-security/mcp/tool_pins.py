"""The client's half: an agent uses only the tool definitions a person reviewed.

A tool's description is text the model obeys, written by whoever runs the
server. A server can be honest when it is approved and different the next day.
So the app that hosts the model keeps a lock file with a digest of every
definition, whole, and a definition that does not match is left out.

    python tool_pins.py helpdesk listing.json             # what is not approved?
    python tool_pins.py helpdesk listing.json --approve   # approve what it shows

A listing is `{"instructions": "...", "tools": [...]}`, as the server sent them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import shared_paths  # noqa: F401
from wire_format import strict_loads

LOCK = Path(__file__).with_name("tools.lock.json")
# No underscore in a server's id, so "server__tool" splits one way only.
_SERVER_ID = re.compile(r"[a-z][a-z0-9-]{0,31}")
_TOOL_NAME = re.compile(r"[A-Za-z0-9_.-]{1,128}")


@dataclass(frozen=True)
class Listing:
    """Everything a server says about itself that a model would read."""

    tools: tuple[dict[str, Any], ...]
    instructions: str = ""


@dataclass
class Approved:
    # "server__tool" -> (server, the definition the model may read)
    tools: dict[str, tuple[str, dict[str, Any]]] = field(default_factory=dict)
    instructions: dict[str, str] = field(default_factory=dict)
    refused: list[tuple[str, str, str]] = field(default_factory=list)


def digest(value: Any) -> str:
    """Covers every field, so one that MCP adds next year is covered too."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def approve(listings: Mapping[str, Listing], lock: Mapping[str, Any]) -> Approved:
    """Keep what matches the lock. `listings` is keyed by the id we gave the server,
    never by a name the server gives itself."""
    kept = Approved()
    for server, listing in listings.items():
        reviewed = lock.get(server)
        if reviewed is None or not _SERVER_ID.fullmatch(server):
            kept.refused.append((server, "*", "server not reviewed"))
            continue
        if digest(listing.instructions) == reviewed["instructions"]:
            kept.instructions[server] = listing.instructions
        else:
            kept.refused.append((server, "instructions", "changed since review"))
        names = Counter(str(tool.get("name")) for tool in listing.tools)
        for tool in listing.tools:
            name = str(tool.get("name"))
            if names[name] > 1:
                reason = "listed twice"
            elif name not in reviewed["tools"] or not _TOOL_NAME.fullmatch(name):
                reason = "tool not reviewed"
            elif digest(tool) != reviewed["tools"][name]:
                reason = "changed since review"
            else:
                kept.tools[f"{server}__{name}"] = (server, tool)
                continue
            kept.refused.append((server, name, reason))
    return kept


def lock_entry(listing: Listing) -> dict[str, Any]:
    return {
        "instructions": digest(listing.instructions),
        "tools": {tool["name"]: digest(tool) for tool in listing.tools},
    }


def for_review(value: Any) -> str:
    """Text a person can trust their eyes on. Anything outside plain ASCII is
    written as a code, so an invisible character is visible."""
    return json.dumps(value, indent=2, ensure_ascii=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare a server's tools with the lock file.")
    parser.add_argument("server")
    parser.add_argument("listing", type=Path)
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--lock", type=Path, default=LOCK)
    args = parser.parse_args(argv)
    if not _SERVER_ID.fullmatch(args.server):
        parser.error("a server id is lower-case letters, digits and hyphens")

    sent = strict_loads(args.listing.read_bytes())
    listing = Listing(tuple(sent["tools"]), sent.get("instructions", ""))
    lock = strict_loads(args.lock.read_bytes()) if args.lock.exists() else {}
    refused = approve({args.server: listing}, lock).refused
    by_name = {tool["name"]: tool for tool in listing.tools}
    for _, name, reason in refused:
        print(f"NOT APPROVED  {name}: {reason}")
        everything = {"instructions": listing.instructions, "tools": list(listing.tools)}
        print(for_review(by_name.get(name, everything)))
    if not refused:
        print("Every definition matches the lock file.")
        return 0
    if not args.approve:
        return 1
    if len(by_name) != len(listing.tools):
        print("Not saved: a tool is listed twice.")
        return 1
    lock[args.server] = lock_entry(listing)
    args.lock.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Approved and written to {args.lock.name}. Commit it, so the review is on record.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
