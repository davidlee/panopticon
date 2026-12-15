"""Umbriel's socket and subscription (SL-005 design §5.2).

Where the socket is and what to ask of it; :mod:`panopticon.compositor.ndjson`
does the rest. Unlike niri there is **no ack** — the stream opens directly with
the immediate burst (a full ``windows`` snapshot then a full ``workspaces``
snapshot).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

from panopticon.compositor import ndjson

_SUBSCRIBE_REQUEST = b'{"cmd":"subscribe","events":["windows","workspaces"]}\n'

UMBRIEL_SOCKET_ENV = "UMBRIEL_SOCKET"
XDG_RUNTIME_DIR_ENV = "XDG_RUNTIME_DIR"
WAYLAND_DISPLAY_ENV = "WAYLAND_DISPLAY"


def resolve_socket() -> str:
    """The umbriel socket path: ``$UMBRIEL_SOCKET`` else the derived default.

    Derived path = ``$XDG_RUNTIME_DIR/umbriel-$WAYLAND_DISPLAY.sock``. Raises
    ``KeyError`` if ``$UMBRIEL_SOCKET`` is unset and either derivation var is
    missing — the caller (explicit ``--compositor umbriel``) surfaces an
    actionable error; the auto-probe skips umbriel rather than fabricate a
    ``.../umbriel-None.sock`` (DL-8, checked in ``detect``).
    """
    explicit = os.environ.get(UMBRIEL_SOCKET_ENV)
    if explicit:
        return explicit
    runtime_dir = os.environ[XDG_RUNTIME_DIR_ENV]
    display = os.environ[WAYLAND_DISPLAY_ENV]
    return f"{runtime_dir}/umbriel-{display}.sock"


def frames(sock_path: str, *, connect_timeout: float = 2.0) -> AsyncIterator[dict[str, Any]]:
    """Yield umbriel's events; see :func:`panopticon.compositor.ndjson.frames`."""
    return ndjson.frames(sock_path, _SUBSCRIBE_REQUEST, connect_timeout=connect_timeout)


async def probe(sock_path: str, *, connect_timeout: float = 2.0) -> bool:
    """Connect-validate the subscribe stream for auto-detection (D7)."""
    return await ndjson.probe(sock_path, _SUBSCRIBE_REQUEST, connect_timeout=connect_timeout)
