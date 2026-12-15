"""Orrery's socket and subscription; :mod:`panopticon.compositor.ndjson` does the rest.

The stream opens with a ``snapshot``; there is no acknowledgement. An orrery too
old to have the stream answers with an error, which raises.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from panopticon.compositor import ndjson

ORRERY_SOCKET_ENV = "ORRERY_SOCKET"

# What the projection reads, besides the snapshot that always comes.
_EVENTS = ["focus", "window_title", "window_changed", "context_renamed"]
_SUBSCRIBE_REQUEST = json.dumps({"cmd": "subscribe", "events": _EVENTS}).encode() + b"\n"


def frames(sock_path: str, *, connect_timeout: float = 2.0) -> AsyncIterator[dict[str, Any]]:
    """Yield orrery's events; see :func:`panopticon.compositor.ndjson.frames`."""
    return ndjson.frames(sock_path, _SUBSCRIBE_REQUEST, connect_timeout=connect_timeout)


async def probe(sock_path: str, *, connect_timeout: float = 2.0) -> bool:
    """Connect-validate the event stream for auto-detection (D7)."""
    return await ndjson.probe(sock_path, _SUBSCRIBE_REQUEST, connect_timeout=connect_timeout)
