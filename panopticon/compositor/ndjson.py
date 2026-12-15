"""A subscription to a window manager's socket: one request, then JSON lines.

The impure shell shared by the adapters whose stream opens with an event and no
acknowledgement (umbriel, orrery). Connecting and the first line are bounded by
``connect_timeout``, so a socket that accepts and says nothing fails fast (F-5);
later lines are awaited without limit. Failures raise, and ``run_watcher`` turns
them into a disconnect and a delayed retry.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any

# asyncio's default is 64 KiB; a snapshot can list every window.
LINE_LIMIT = 16 * 1024 * 1024


async def frames(
    sock_path: str, request: bytes, *, connect_timeout: float = 2.0
) -> AsyncIterator[dict[str, Any]]:
    """Send ``request`` and yield one decoded event per line, until end of file.

    A last line cut short counts as the end of file. A line that is not an event,
    such as an error reply, raises :exc:`ConnectionError`.
    """
    reader, writer = await asyncio.wait_for(
        asyncio.open_unix_connection(sock_path, limit=LINE_LIMIT), connect_timeout
    )
    try:
        writer.write(request)
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), connect_timeout)
        while line.endswith(b"\n"):
            if line.strip():
                yield _event(line)
            line = await reader.readline()
    finally:
        writer.close()
        await writer.wait_closed()


async def probe(sock_path: str, request: bytes, *, connect_timeout: float = 2.0) -> bool:
    """``True`` once one event arrives; raises if none does. Never reads further."""
    async with aclosing(frames(sock_path, request, connect_timeout=connect_timeout)) as events:
        async for _ in events:
            return True
    raise ConnectionError(f"{sock_path} closed without sending an event")


def _event(line: bytes) -> dict[str, Any]:
    event = json.loads(line)
    if not isinstance(event, dict) or "event" not in event:
        raise ConnectionError(f"not an event: {line[:200].decode(errors='replace').strip()}")
    return event
