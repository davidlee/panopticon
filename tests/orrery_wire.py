"""Builders for orrery's event stream (test support, IMP-007).

The shapes are those of orrery's ``docs/control-socket.md`` § The event stream.
"""

from __future__ import annotations

TS = "2026-12-16T09:14:49.954+11:00"


def win(id: str, **over) -> dict:
    """A window record; ghostty, in context ``c1``, by default."""
    base = {
        "id": id,
        "app_id": "com.mitchellh.ghostty",
        "title": f"win-{id}",
        "contexts": ["c1"],
        "attributes": {},
    }
    return {**base, **over}


def ctx(id: str, position: int | None, name: str | None = None, role: str = "sequence") -> dict:
    """A context record. The pinned context and pads have no position."""
    return {"id": id, "name": name, "position": position, "role": role}


def _focus(window, context, layer, locked) -> dict:
    return {"window": window, "context": context, "layer": layer, "locked": locked}


def snapshot(window=None, context=None, *, layer=False, locked=False) -> dict:
    return {
        "event": "snapshot",
        "ts": TS,
        "started": TS,
        "restored": True,
        "config_loaded": TS,
        "contexts": [context] if context else [],
        "windows": [window] if window else [],
        "current": context,
        "focus": _focus(window, context, layer, locked),
    }


def focus(window=None, context=None, *, layer=False, locked=False) -> dict:
    return {"event": "focus", "ts": TS, **_focus(window, context, layer, locked)}


def window_title(window: dict) -> dict:
    return {"event": "window_title", "ts": TS, "window": window}


def window_changed(window: dict) -> dict:
    return {"event": "window_changed", "ts": TS, "window": window}


def context_renamed(context: dict) -> dict:
    return {"event": "context_renamed", "ts": TS, "context": context}


def stopping() -> dict:
    return {"event": "stopping", "ts": TS}
