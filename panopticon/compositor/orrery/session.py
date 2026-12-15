"""Orrery session: the event stream as snapshot-first neutral observations.

The first line has the whole state and every later event stands alone, so there
is no burst to buffer (contrast niri) and nothing to hold back (contrast umbriel).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import aclosing, asynccontextmanager
from typing import Any

from panopticon.compositor.diff import compact, diff_state
from panopticon.compositor.model import DesktopObservation, DesktopState
from panopticon.compositor.orrery.projection import OrreryProjection
from panopticon.compositor.orrery.protocol import frames


class OrrerySession:
    """A live orrery subscription as a stream of observations."""

    def __init__(self, frames: Callable[[], AsyncIterator[dict[str, Any]]]) -> None:
        self._frames = frames

    async def observations(self) -> AsyncIterator[DesktopObservation]:
        proj = OrreryProjection()
        state: DesktopState | None = None
        async with aclosing(self._frames()) as events:
            async for event in events:
                proj = proj.apply(event)
                new = proj.to_state()
                if state is None:
                    if event.get("event") != "snapshot":
                        return  # orrery stopped before it had any state to send
                    obs = DesktopObservation("snapshot", compact(new.to_dict()), new)
                else:
                    obs = diff_state(state, new)
                if obs is not None:
                    state = new
                    yield obs


class OrreryClient:
    """A :class:`CompositorClient` over the event stream at ``sock_path``."""

    producer = "orrery"

    def __init__(self, sock_path: str) -> None:
        self._sock = sock_path

    def session(self):
        return self._open()

    @asynccontextmanager
    async def _open(self) -> AsyncIterator[OrrerySession]:
        yield OrrerySession(lambda: frames(self._sock))
